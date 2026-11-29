import math
import threading

import numpy as np

from .blocks import AIR, SOLID, STONE, TARGET
from .config import CS, H, SEED
from .worldgen import (biome_at, biome_weights, generate_chunk, generate_chunk_v2, generate_chunk_v5, generate_legacy,
                       generate_flat, generate_plains, plains_biome_at, plains_biome_weights)

GENERATOR = 5                # «Красивый» + пещеры со входом с поверхности
PREV_GENERATOR = 4           # прежний «Красивый» (пещеры только под землёй), для старых сохранений
LEGACY_GENERATOR = 2
FLAT_GENERATOR = 3
PLAINS_GENERATOR = 6         # «Равнины»: быстрая numpy-генерация, озёра, рощи
ALL_GENERATORS = (1, LEGACY_GENERATOR, PREV_GENERATOR, GENERATOR, FLAT_GENERATOR, PLAINS_GENERATOR)


class Chunk:
    __slots__ = ("cx", "cz", "blocks", "version", "modified")

    def __init__(self, cx, cz, blocks):
        self.cx, self.cz, self.blocks = cx, cz, blocks
        self.version = 0
        self.modified = False


class World:
    def __init__(self, seed: int = SEED, generator: int = GENERATOR):
        if generator not in ALL_GENERATORS:
            raise ValueError(f"Неизвестная версия генератора мира: {generator}")
        self.generator = generator
        self._generate = {1: generate_legacy, LEGACY_GENERATOR: generate_chunk_v2,
                          PREV_GENERATOR: generate_chunk, GENERATOR: generate_chunk_v5,
                          FLAT_GENERATOR: generate_flat, PLAINS_GENERATOR: generate_plains}[generator]
        self.seed = seed
        self.chunks: dict[tuple[int, int], Chunk] = {}
        self.lock = threading.RLock()
        self._inflight: dict[tuple[int, int], threading.Event] = {}

    def get_chunk(self, cx, cz) -> Chunk:
        """Возвращает чанк, генерируя его при необходимости.

        Генерация идёт ВНЕ общей блокировки: раньше пока воркер генерировал чанк, главный поток
        (физика, погода, звук) ждал self.lock и кадры проваливались. Теперь лок берётся только
        на мгновенную вставку в словарь, а два потока, просящие один чанк, ждут друг друга по Event.
        """
        key = (cx, cz)
        ch = self.chunks.get(key)
        if ch is not None:
            return ch
        while True:
            with self.lock:
                ch = self.chunks.get(key)
                if ch is not None:
                    return ch
                ev = self._inflight.get(key)
                if ev is None:
                    ev = self._inflight[key] = threading.Event()
                    mine = True
                else:
                    mine = False
            if not mine:
                ev.wait(5.0)
                continue
            try:
                ch = Chunk(cx, cz, self._generate(cx, cz, self.seed))
                with self.lock:
                    ch = self.chunks.setdefault(key, ch)
                return ch
            finally:
                with self.lock:
                    self._inflight.pop(key, None)
                ev.set()

    def get_block(self, x, y, z) -> int:
        if y < 0:
            return STONE
        if y >= H:
            return AIR
        return int(self.get_chunk(x >> 4, z >> 4).blocks[x & 15, y, z & 15])

    def set_block(self, x, y, z, b):
        self.set_blocks([(x, y, z, b)])

    def set_blocks(self, changes):
        """Apply a batch and increment each touched chunk version once."""
        touched = {}
        with self.lock:
            for x, y, z, block in changes:
                if y < 0 or y >= H:
                    continue
                key = (int(x) >> 4, int(z) >> 4)
                ch = touched.get(key)
                if ch is None:
                    ch = self.get_chunk(*key)
                    touched[key] = ch
                ch.blocks[int(x) & 15, int(y), int(z) & 15] = int(block)
            for ch in touched.values():
                ch.version += 1
                ch.modified = True

    def biome(self, x, z):
        if self.generator == PLAINS_GENERATOR:
            return plains_biome_at(x, z, self.seed)
        return biome_at(x, z, self.seed) if self.generator in (GENERATOR, LEGACY_GENERATOR) else 0

    def biome_weights(self, x, z):
        if self.generator == PLAINS_GENERATOR:
            return plains_biome_weights(x, z, self.seed)
        if self.generator in (GENERATOR, LEGACY_GENERATOR):
            return biome_weights(x, z, self.seed)
        return (1.0, 0.0, 0.0, 0.0)

    def surface_y(self, x, z) -> int:
        col = self.get_chunk(x >> 4, z >> 4).blocks[x & 15, :, z & 15]
        nz = np.nonzero(SOLID[col])[0]
        return int(nz.max()) if len(nz) else 0

    def terrain_surface_y(self, x, z) -> int:
        """Highest terrain block, excluding trunks and foliage overhead.

        This lets the weather renderer distinguish a cave from standing under a
        tree canopy: leaves/trunks block the vertical sky ray but are not terrain.
        """
        from .blocks import WOOD, BIRCH, SPRUCE, WILLOW, LEAVES, BIRCH_LEAVES, NEEDLES, WILLOW_LEAVES
        col = self.get_chunk(x >> 4, z >> 4).blocks[x & 15, :, z & 15]
        solid = SOLID[col].copy()
        for block in (WOOD, BIRCH, SPRUCE, WILLOW, LEAVES, BIRCH_LEAVES, NEEDLES, WILLOW_LEAVES):
            solid &= col != block
        nz = np.nonzero(solid)[0]
        return int(nz.max()) if len(nz) else 0

    def sky_exposed(self, x, y, z) -> bool:
        if y >= H - 1:
            return True
        col = self.get_chunk(x >> 4, z >> 4).blocks[x & 15, y + 1:, z & 15]
        return not SOLID[col].any()

    def is_underground(self, x, y, z, depth=3) -> bool:
        """True in caves, false under trees or small roofs on the surface."""
        iy = int(y)
        if self.sky_exposed(int(x), iy, int(z)):
            return False
        return self.terrain_surface_y(int(x), int(z)) - iy >= int(depth)

    def raycast(self, origin, d, max_dist=6.0):
        """Возвращает (клетка попадания, предыдущая клетка) или (None, None)."""
        pos = [float(origin[0]), float(origin[1]), float(origin[2])]
        cell = [math.floor(p) for p in pos]
        step, tmax, tdelta = [0, 0, 0], [math.inf] * 3, [math.inf] * 3
        for i in range(3):
            if d[i] > 0:
                step[i], tdelta[i], tmax[i] = 1, 1.0 / d[i], (cell[i] + 1 - pos[i]) / d[i]
            elif d[i] < 0:
                step[i], tdelta[i], tmax[i] = -1, -1.0 / d[i], (pos[i] - cell[i]) / -d[i]
        prev, t = None, 0.0
        while t <= max_dist:
            if TARGET[self.get_block(*cell)]:
                return tuple(cell), prev
            prev = tuple(cell)
            i = tmax.index(min(tmax))
            t = tmax[i]
            cell[i] += step[i]
            tmax[i] += tdelta[i]
        return None, None
