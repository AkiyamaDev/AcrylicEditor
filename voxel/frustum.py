"""Cheap view-frustum visibility checks shared by players and dropped items."""
from __future__ import annotations

import math
import numpy as np


def in_view_frustum(delta, forward, aspect=16.0 / 9.0, vertical_fov=75.0,
                    horizontal_radius=0.45, vertical_radius=0.8) -> bool:
    """Return whether a bounding centre/radius intersects the camera frustum.

    `vertical_fov` follows the game's projection convention. Small object margins
    avoid popping when only an arm, head, or item corner enters the screen.
    """
    d = np.asarray(delta, dtype=np.float64)
    f = np.asarray(forward, dtype=np.float64)
    fn = float(np.linalg.norm(f))
    if fn <= 1e-9:
        return True
    f /= fn
    forward_depth = float(np.dot(d, f))
    if forward_depth <= 0.02:
        return False

    right = np.cross(f, np.array([0.0, 1.0, 0.0], dtype=np.float64))
    rn = float(np.linalg.norm(right))
    if rn <= 1e-8:
        right = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    else:
        right /= rn
    up = np.cross(right, f)

    half_vertical = math.tan(math.radians(max(20.0, min(140.0, float(vertical_fov))) * 0.5))
    half_horizontal = half_vertical * max(0.1, float(aspect))
    horizontal = abs(float(np.dot(d, right)))
    vertical = abs(float(np.dot(d, up)))
    return (horizontal <= forward_depth * half_horizontal + max(0.0, horizontal_radius)
            and vertical <= forward_depth * half_vertical + max(0.0, vertical_radius))
