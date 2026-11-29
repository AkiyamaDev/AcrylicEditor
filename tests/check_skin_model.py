"""CPU-only tests for Minecraft skin geometry and protocol image validation."""
import base64
import io
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from voxel.protocol import sanitize_skin_png
from voxel.remote import build_skinned_player, RemotePlayer


def encode_skin(size, color):
    image = Image.new("RGBA", size, color)
    stream = io.BytesIO()
    image.save(stream, format="PNG", optimize=True)
    return base64.b64encode(stream.getvalue()).decode("ascii")


def main():
    modern = encode_skin((64, 64), (90, 160, 220, 255))
    legacy = encode_skin((64, 32), (180, 120, 80, 255))
    assert sanitize_skin_png(modern) == modern
    assert sanitize_skin_png(legacy) == legacy
    assert sanitize_skin_png("not-base64") == ""
    assert sanitize_skin_png(base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x"*32).decode()) == ""

    for is_legacy in (False, True):
        vertices = build_skinned_player(np.zeros(3), yaw=0.25, swing=0.2, crouch=0.0, legacy=is_legacy)
        assert vertices.ndim == 2 and vertices.shape[1] == 5
        assert np.isfinite(vertices).all()
        assert vertices[:, 3:].min() >= 0 and vertices[:, 3:].max() <= 1
        assert vertices[:, 1].min() >= -0.02 and vertices[:, 1].max() <= 1.7
    p = RemotePlayer(7, "SkinUser", (0, 0, 0), skin_data=modern)
    assert p.skin_data == modern and not p.legacy_skin
    assert len(build_skinned_player(np.zeros(3), legacy=False)) > len(build_skinned_player(np.zeros(3), legacy=True))
    print("[ok] modern/legacy Minecraft skins: PNG validation, UV geometry, body bounds, remote player data")


if __name__ == "__main__":
    main()
