"""Small deterministic cellular flow simulation for water and viscous lava."""
from __future__ import annotations

from collections import deque

from .blocks import AIR, WATER, LAVA, IS_PLANT, LEAVES, BIRCH_LEAVES, NEEDLES, WILLOW_LEAVES
from .config import H

LEAVES_SET = {LEAVES, BIRCH_LEAVES, NEEDLES, WILLOW_LEAVES}
DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))


class FluidSimulation:
    def __init__(self, world):
        self.world = world
        self.water: dict[tuple[int, int, int], int] = {}
        self.lava: dict[tuple[int, int, int], int] = {}
        self._water_queue = deque()
        self._lava_queue = deque()
        self.elapsed_water = 0.0
        self.elapsed_lava = 0.0

    def set_world(self, world):
        self.world = world
        self.water.clear(); self.lava.clear()
        self._water_queue.clear(); self._lava_queue.clear()
        self.elapsed_water = self.elapsed_lava = 0.0

    def activate(self, x, y, z, block=None):
        b = self.world.get_block(x, y, z) if block is None else int(block)
        pos = (int(x), int(y), int(z))
        if b == WATER and pos not in self.water:
            self.water[pos] = 0; self._water_queue.append(pos)
        elif b == LAVA and pos not in self.lava:
            self.lava[pos] = 0; self._lava_queue.append(pos)

    def seed_near(self, x, y, z):
        for dx, dy, dz in ((0,0,0),(0,-1,0),(1,0,0),(-1,0,0),(0,0,1),(0,0,-1)):
            self.activate(x+dx, y+dy, z+dz)

    def update(self, dt, edit, budget=24):
        self.elapsed_water += dt
        self.elapsed_lava += dt
        if self.elapsed_water >= 0.16:
            self.elapsed_water %= 0.16
            self._step(WATER, self.water, self._water_queue, edit, budget, horizontal_limit=4)
        if self.elapsed_lava >= 0.72:
            self.elapsed_lava %= 0.72
            self._step(LAVA, self.lava, self._lava_queue, edit, max(4, budget // 2), horizontal_limit=2)

    def _step(self, fluid, levels, q, edit, budget, horizontal_limit):
        changes = []
        for _ in range(min(budget, len(q))):
            pos = q.popleft()
            level = levels.pop(pos, None)
            if level is None:
                continue
            x, y, z = pos
            if y <= 0 or y >= H - 1 or self.world.get_block(x, y, z) != fluid:
                continue
            targets = []
            below = (x, y-1, z)
            b = self.world.get_block(*below)
            if b == AIR or IS_PLANT[b] or (fluid == LAVA and b in LEAVES_SET):
                targets.append((below, 0))
            else:
                if level < horizontal_limit:
                    for dx, dz in DIRECTIONS:
                        n = (x+dx, y, z+dz)
                        nb = self.world.get_block(*n)
                        if nb == AIR or IS_PLANT[nb] or (fluid == LAVA and nb in LEAVES_SET):
                            targets.append((n, level+1))
            for target, next_level in targets:
                if len(changes) >= budget:
                    q.append(pos); levels[pos] = level
                    break
                if target not in levels and self.world.get_block(*target) != fluid:
                    changes.append((*target, fluid))
                    levels[target] = next_level
                    q.append(target)
            # Revisit source only if it still has unused horizontal reach; this makes flow expand gradually.
        if changes:
            edit(changes)
