"""Быстрые проверки плавного смешивания биомов и независимой скорости погоды."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from voxel import atmosphere  # noqa: E402
from voxel.worldgen import biome_weights, generate_chunk  # noqa: E402
from voxel.world import World  # noqa: E402
from voxel.blocks import LEAVES, STONE  # noqa: E402


def main():
    seed = 1337
    previous = None
    for x in range(-30, 151):
        weights = biome_weights(x, 54, seed)
        assert len(weights) == 4
        assert abs(sum(weights) - 1.0) < 1e-8
        if previous is not None:
            # Вес биома не должен резко прыгать при перемещении на один блок.
            assert max(abs(a - b) for a, b in zip(previous, weights)) < 0.06
        previous = weights

    # Погода в одной и той же реальной секунде не зависит от скорости суток.
    old_day_length = atmosphere.DAY_LENGTH
    try:
        weights = biome_weights(50, 54, seed)
        atmosphere.DAY_LENGTH = 240.0
        fast_day = atmosphere.sample(seed, 2, 0.3, weights, weather_time=40.0)
        atmosphere.DAY_LENGTH = 1200.0
        slow_day = atmosphere.sample(seed, 2, 0.3, weights, weather_time=40.0)
        assert fast_day.rain == slow_day.rain
        assert fast_day.snow == slow_day.snow
        assert fast_day.cloud == slow_day.cloud
    finally:
        atmosphere.DAY_LENGTH = old_day_length

    # Проверяем, что новый алгоритм применяется к реальной генерации чанков.
    chunk = generate_chunk(0, 0, seed)
    assert chunk.shape[0] == 16 and chunk.shape[2] == 16
    assert chunk.dtype.name == "uint8"
    assert (chunk == generate_chunk(0, 0, seed)).all()

    # Precipitation is blocked underground, but a tree canopy is not treated as a cave.
    world = World(seed, generator=3)
    world.set_block(8, 8, 8, LEAVES)
    assert not world.is_underground(8, 6, 8, depth=3)
    world.set_block(9, 16, 9, STONE)
    assert world.is_underground(9, 10, 9, depth=3)
    assert not world.is_underground(10, 5, 10, depth=3)
    print("OK: плавные веса биомов, погода 240/1200 сек, осадки под кронами и в пещерах")


if __name__ == "__main__":
    main()
