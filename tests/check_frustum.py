"""CPU-only view-frustum checks for remote avatars and item drops."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from voxel.frustum import in_view_frustum


def main():
    forward = (0.0, 0.0, -1.0)
    assert in_view_frustum((0.0, 0.0, -5.0), forward, 16/9, 75)
    assert not in_view_frustum((0.0, 0.0, 5.0), forward, 16/9, 75)
    assert not in_view_frustum((12.0, 0.0, -5.0), forward, 16/9, 75)
    assert not in_view_frustum((0.0, 12.0, -5.0), forward, 16/9, 75)
    # Close objects crossing the edge remain visible thanks to radius margins.
    assert in_view_frustum((1.0, 0.0, -1.0), forward, 16/9, 75, .8, .8)
    print("[ok] удалённые игроки и предметы за экраном/позади камеры не попадают в рендер")


if __name__ == "__main__":
    main()
