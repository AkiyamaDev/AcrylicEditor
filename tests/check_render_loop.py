"""Source-level regression: uncapped redraw with bounded simulation."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "voxel" / "game.py").read_text(encoding="utf-8")

assert "vsync=False" in source
assert "pyglet.clock.schedule(self.update)" in source
assert "pyglet.app.run(0)" in source
update_start = source.index("    def update(self, dt):")
update_end = source.index("    def update_sound(", update_start)
update_source = source[update_start:update_end]
assert "_physics_accumulator" in update_source
assert "_world_accumulator" in update_source
print("[ok] VSync off, uncapped Pyglet redraw, physics/world updates remain fixed-step")
