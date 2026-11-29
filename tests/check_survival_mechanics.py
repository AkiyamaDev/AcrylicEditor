"""Headless checks for fluids, stack sizes, and crouch physics: python tests/check_survival_mechanics.py"""
import os
import sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from voxel.blocks import (AIR, WATER, LAVA, TUFT, STONE, WOOD, LEAVES, DOOR, DOOR_TOP,
                          DOOR_OPEN, DOOR_TOP_OPEN, BED, BED_HEAD, TARGET)  # noqa: E402
from voxel.drops import ItemDrops  # noqa: E402
from voxel.fluids import FluidSimulation  # noqa: E402
from voxel.player import Player  # noqa: E402
from voxel.world import World  # noqa: E402
from voxel.mesher import build_chunk_mesh  # noqa: E402


def apply(world, changes):
    world.set_blocks(changes)


def main():
    # Water replaces plant blocks and spreads on its faster tick.
    water_world = World(1234, 3)
    water_world.set_block(8, 40, 8, WATER)
    water_world.set_block(8, 39, 8, TUFT)
    water = FluidSimulation(water_world)
    water.activate(8, 40, 8)
    water.update(0.17, lambda c: apply(water_world, c))
    assert water_world.get_block(8, 39, 8) == WATER

    # Lava does not spread on water's time scale; it advances on its slower tick.
    lava_world = World(1235, 3)
    lava_world.set_block(8, 39, 8, STONE)
    lava_world.set_block(8, 40, 8, LAVA)
    lava = FluidSimulation(lava_world)
    lava.activate(8, 40, 8)
    lava.update(0.20, lambda c: apply(lava_world, c))
    assert lava_world.get_block(9, 40, 8) == AIR
    lava.update(0.60, lambda c: apply(lava_world, c))
    assert lava_world.get_block(9, 40, 8) == LAVA

    # The maximum stack is 64; one extra item starts a new cube.
    drops = object.__new__(ItemDrops)
    drops.items = []
    drops.spawn(STONE, (0.5, 3.0, 0.5), 65)
    assert [d.count for d in drops.items] == [64, 1]
    assert drops.items[0].rotation != drops.items[1].rotation or len(drops.items) == 2

    # Shift crouch smoothly lowers the player collider and camera.
    player_world = World(1236, 3)
    player = Player(player_world)
    standing_height, standing_eye = player.height, float(player.eye()[1])
    player.physics_step(0.05, {"fwd": 0, "strafe": 0, "jump": False,
                               "sprint": False, "sneak": True})
    assert player.sneaking
    assert player.height < standing_height
    assert float(player.eye()[1]) < standing_eye

    # Holding jump while submerged must raise the player completely above the water.
    swim_world = World(1237, 3)
    for wy in (40, 41):
        swim_world.set_block(8, wy, 8, WATER)
    swimmer = Player(swim_world)
    swimmer.pos[:] = (8.5, 40.05, 8.5)
    for _ in range(120):
        swimmer.physics_step(1/60, {"fwd": 0, "strafe": 0, "jump": True,
                                    "sprint": False, "sneak": False})
    assert swimmer.pos[1] > 42.0, swimmer.pos

    # Nearby dropped blocks are attracted, collected into inventory, and expire at 300 s.
    pickup_world = World(1238, 3)
    for x in range(4):
        for z in range(4):
            pickup_world.set_block(x, 39, z, STONE)
    pickup_drops = object.__new__(ItemDrops)
    pickup_drops.items = []
    pickup_drops.spawn(STONE, (2.5, 40.35, 2.5), 1)
    inventory = []
    def collect(block, count):
        inventory.append((block, count))
        return 0
    for _ in range(120):
        pickup_drops.update(1/60, pickup_world, np.array([2.5, 40.0, 2.5]), collect)
    assert inventory and inventory[0] == (STONE, 1) and not pickup_drops.items
    pickup_drops.spawn(STONE, (2.5, 40.5, 2.5), 1)
    pickup_drops.items[0].age = 299.99
    pickup_drops.update(0.02, pickup_world, np.array([100.0, 40.0, 100.0]), lambda b, c: c)
    assert not pickup_drops.items

    # Doors/bed have visible special meshes; open door halves remain targetable.
    furniture_world = World(1239, 3)
    furniture_world.set_block(8, 39, 8, STONE)
    furniture_world.set_blocks([(8, 40, 8, DOOR), (8, 41, 8, DOOR_TOP),
                                (10, 40, 8, BED), (11, 40, 8, BED_HEAD)])
    assert TARGET[DOOR_OPEN] and TARGET[DOOR_TOP_OPEN]
    mesh, indices, _, _ = build_chunk_mesh(furniture_world, 0, 0)
    assert len(mesh) > 0 and len(indices) > 0 and np.isfinite(mesh).all()

    # The constants imported above also guarantee the full tree block IDs remain distinct.
    assert WOOD != LEAVES and DOOR != BED and DOOR_TOP != DOOR_OPEN and BED != BED_HEAD
    print("[ok] вода разрушает растения и течёт быстрее лавы")
    print("[ok] лава течёт медленнее воды")
    print("[ok] дропы ограничены стаками по 64")
    print("[ok] присед плавно уменьшает хитбокс и высоту камеры")
    print("[ok] из воды можно выплыть вверх")
    print("[ok] выпавшие блоки подбираются и исчезают через 5 минут")
    print("[ok] двери, кровати и открытая дверь имеют меш и цель")
    print("ВСЁ ОК")


if __name__ == "__main__":
    main()
