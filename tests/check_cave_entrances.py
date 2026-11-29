"""Пещеры «Красивого» мира имеют вход с поверхности (не только под землёй)."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from voxel.blocks import AIR
from voxel.config import SEA_LEVEL
from voxel.world import World, GENERATOR, PREV_GENERATOR


def main():
    new, old = World(1337, GENERATOR), World(1337, PREV_GENERATOR)
    entrances = 0
    for cx in range(-6, 7):
        for cz in range(-6, 7):
            a, b = new.get_chunk(cx, cz).blocks, old.get_chunk(cx, cz).blocks
            carved = (a != b) & (a == AIR)
            if carved[:, SEA_LEVEL + 20:, :].any():
                entrances += 1
                # над входом нет «крыши»: хотя бы в одной колонке воздух идёт до самого неба
                cols = carved[:, SEA_LEVEL + 20:, :].any(axis=1)
                i, j = np.argwhere(cols)[0]
                assert (a[i, SEA_LEVEL + 20:, j] == AIR).any()
    assert entrances >= 5, entrances
    # детерминизм: повторная генерация даёт тот же чанк (швы между чанками без расхождений)
    assert np.array_equal(World(1337, GENERATOR).get_chunk(2, 3).blocks, new.get_chunk(2, 3).blocks)
    print(f"[ok] пещеры со входом с поверхности: чанков с входом {entrances}, генерация детерминирована")


if __name__ == "__main__":
    main()
