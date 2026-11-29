"""Регрессия: 3D-превью использует Context.scissor, без SCISSOR_TEST enum."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import voxel.remote as remote


class FakeGL:
    # ModernGL 5.13 does not export SCISSOR_TEST; scissor is set via ctx.scissor.
    DEPTH_TEST = 1
    BLEND = 2
    SRC_ALPHA = 3
    ONE_MINUS_SRC_ALPHA = 4


class FakeContext:
    def __init__(self, initial_scissor=None):
        self.viewport = (0, 0, 1280, 720)
        self.scissor = initial_scissor
        self.blend_func = None
        self.enabled = None
        self.events = []

    def enable_only(self, flags):
        self.enabled = flags
        self.events.append(("enable_only", flags))

    def clear(self, *args, **kwargs):
        self.events.append(("clear", args, kwargs))


def run_case(initial_scissor, fail_draw=False):
    remote.moderngl = FakeGL
    renderer = remote.RemotePlayers.__new__(remote.RemotePlayers)
    renderer.ctx = FakeContext(initial_scissor)
    texture = object()
    draw_calls = []

    def fake_draw(vertices, mvp, skin_texture, *args, **kwargs):
        draw_calls.append((vertices.shape, mvp, skin_texture))
        if fail_draw:
            raise RuntimeError("synthetic draw failure")

    renderer._draw_skin_mesh = fake_draw
    old_viewport = renderer.ctx.viewport
    try:
        renderer.draw_preview(texture, (1280, 720), (200, 100, 240, 400))
    except RuntimeError as exc:
        if not fail_draw or str(exc) != "synthetic draw failure":
            raise

    assert renderer.ctx.viewport == old_viewport, "viewport must be restored"
    assert renderer.ctx.scissor == initial_scissor, "scissor must be restored"
    assert renderer.ctx.enabled == FakeGL.BLEND, "post-preview baseline state should be BLEND"
    assert renderer.ctx.blend_func == (FakeGL.SRC_ALPHA, FakeGL.ONE_MINUS_SRC_ALPHA)
    assert len(draw_calls) == 1, "preview mesh should be drawn once"
    scissor_events = [e for e in renderer.ctx.events if e[0] == "scissor"]
    assert scissor_events == [], "scissor is managed through the property, not an enum"


def main():
    run_case(None)
    run_case((10, 20, 30, 40))
    run_case(None, fail_draw=True)
    print("[ok] skin preview uses Context.scissor and restores state, including on errors")


if __name__ == "__main__":
    main()
