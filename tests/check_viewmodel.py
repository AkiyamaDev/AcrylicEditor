"""Проверка геометрии и UV первого лица без создания OpenGL-контекста."""
import os
import sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from voxel.viewmodel import build_arm_vertices, _cube_vertices, _projection, _rot_y, _rot_x


def main():
    base = build_arm_vertices(False)
    overlay = build_arm_vertices(True)
    item = _cube_vertices(3)
    for name, vertices in (("arm", base), ("sleeve", overlay), ("item", item)):
        assert vertices.shape == (36, 5), (name, vertices.shape)
        assert np.isfinite(vertices).all()
        assert (vertices[:, 3:] >= 0).all() and (vertices[:, 3:] <= 1).all()
    assert np.ptp(base[:, 0]) > .24 and np.ptp(base[:, 1]) > .74
    assert np.ptp(base[:, 2]) > .24
    assert np.ptp(overlay[:, 0]) > np.ptp(base[:, 0])
    # The viewmodel projection uses the same near/far planes and FOV as the world camera.
    projection = _projection(16/9, 75.0)
    assert projection.shape == (4, 4) and np.isfinite(projection).all()
    assert _projection(16/9, 60.0)[0, 0] > projection[0, 0]
    assert _rot_y(0.1).shape == (4, 4) and _rot_x(0.1).shape == (4, 4)
    assert np.isfinite(_rot_y(0.1) @ _rot_x(-0.05)).all()

    # Camera turns are followed with damping instead of snapping rigidly.
    class Camera:
        yaw = 1.0
        pitch = 0.5
    from voxel.viewmodel import ViewModel
    vm = ViewModel.__new__(ViewModel)
    vm.follow_yaw = 0.0
    vm.follow_pitch = 0.0
    vm.lag_yaw = vm.lag_pitch = 0.0
    vm.update(Camera(), 1/60)
    assert 0.0 < vm.follow_yaw < Camera.yaw
    assert 0.0 < vm.follow_pitch < Camera.pitch
    assert vm.lag_yaw > 0.0 and vm.lag_pitch > 0.0
    print("[ok] 3D-рука, внешний слой рукава, предмет и плавное следование за камерой")


if __name__ == "__main__":
    main()
