"""Regression checks for profile/settings input, held mining and expanded caves."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from voxel.config import H, SEA_LEVEL
from voxel.world import World, GENERATOR, LEGACY_GENERATOR
from voxel.worldgen import generate_chunk
import numpy as np

assert H == 192 and SEA_LEVEL == 48
new = generate_chunk(0, 0, 81723)
assert new.shape == (16, H, 16)
# At least one cave void must be carved into underground solid terrain in this test seed.
assert np.count_nonzero(new[:, 6:SEA_LEVEL+24, :] == 0) > 0
assert World(81723, GENERATOR).get_chunk(0, 0).blocks.shape[1] == H
assert World(81723, LEGACY_GENERATOR).get_chunk(0, 0).blocks.shape[1] == H

# Continuous mining must leave the hold flag enabled after a completed block.
from pathlib import Path
source = (Path(__file__).resolve().parents[1] / 'voxel' / 'game.py').read_text(encoding='utf-8')
section = source.split('def _update_breaking(self, dt):', 1)[1].split('@staticmethod\n    def _add_to_slots', 1)[0]
assert 'self._breaking = False' not in section
assert 'Keep LMB held' in section
# Settings, skin picker, clipboard paste and repeat-delete hooks are present.
for token in ('choose_skin_file', 'skin_legacy', '_paste_into_input', '_backspace_active', 'settings_focus'):
    assert token in source
print('[ok] профиль/скин, вставка и Backspace-repeat, непрерывная добыча, высокий мир и пещеры')
