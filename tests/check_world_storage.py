"""Проверка сохранений и трёх типов одиночных миров."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from voxel.blocks import STONE, GRASS, WOOD, DOOR, DOOR_TOP, BED, BED_HEAD
from voxel.player import Player
from voxel.world import World, PLAINS_GENERATOR as GENERATOR
from voxel.world_storage import create_world, list_worlds, load_world, save_world


def main():
    root = tempfile.mkdtemp(prefix="acrylic_worlds_")
    expected_labels = {"beautiful": "Красивый", "normal": "Обычный", "flat": "Плоский"}
    for kind, generator in (("beautiful", GENERATOR), ("normal", 1), ("flat", 3)):
        world, meta = create_world("Проверка " + kind, kind, seed=12345, root=root)
        assert world.generator == generator
        if kind == "flat":
            chunk = world.get_chunk(0, 0).blocks
            heights = [world.surface_y(x, z) for x in (0, 8, 15) for z in (0, 8, 15)]
            assert set(heights) == {4}, heights
            assert int(chunk[8, 4, 8]) == GRASS
        player = Player(world)
        player.pos[:] = (12.5, 9.0, -3.5)
        world.set_block(8, 5, 8, STONE)
        world.set_blocks([(9, 5, 8, DOOR), (9, 6, 8, DOOR_TOP), (10, 5, 8, BED), (11, 5, 8, BED_HEAD)])
        player.health = 13.0
        bag = [0] * 27
        bag_counts = [0] * 27
        bag[4], bag_counts[4] = WOOD, 12
        assert save_world(meta["path"], meta["name"], world, day=6, tod=.25,
                          tod_run=False, weather_time=19.5, player=player,
                          hotbar=[3, 8, 9, 5, 11, 12, 13, 14, 4], selected=2,
                          main_inventory=bag, main_counts=bag_counts)
        restored, data, restored_meta = load_world(meta["path"])
        assert restored.seed == 12345 and restored.generator == generator
        assert restored.get_block(8, 5, 8) == STONE
        assert restored.get_block(9, 5, 8) == DOOR and restored.get_block(9, 6, 8) == DOOR_TOP
        assert restored.get_block(10, 5, 8) == BED
        assert restored.get_block(11, 5, 8) == BED_HEAD
        assert data["player"]["health"] == 13.0
        assert data["day"] == 6 and data["tod"] == .25 and data["run"] is False
        assert data["weather_time"] == 19.5 and data["player"]["pos"] == [12.5, 9.0, -3.5]
        assert data["main_inventory"][4] == WOOD and data["main_counts"][4] == 12
        assert restored_meta["name"] == meta["name"]
        assert restored_meta["type"] == expected_labels[kind]
    listed = list_worlds(root)
    assert len(listed) == 3
    assert {item["generator"] for item in listed} == {1, 3, GENERATOR}
    assert {item["type"] for item in listed} == set(expected_labels.values())
    print("[ok] beautiful/normal/flat: генерация, изменение блоков, позиция игрока, время и автосохранение")
    print("[ok] список из нескольких сохранённых миров читается без загрузки чанков")


if __name__ == "__main__":
    main()
