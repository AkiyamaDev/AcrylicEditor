"""Регрессия: рука рисуется с отсечением граней без теста глубины; пустая рука ИЛИ блок, не вместе."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from voxel.viewmodel import ViewModel


class FakeFramebuffer:
    def __init__(self):
        self.depth_mask = True


class FakeContext:
    __slots__ = ("fbo", "blend_func", "enabled")

    def __init__(self):
        self.fbo = FakeFramebuffer()
        self.blend_func = None
        self.enabled = None

    @property
    def depth_func(self):
        # Mirrors ModernGL 5.x: the property is write-only and its getter fails.
        raise NotImplementedError("depth_func is write-only in ModernGL")

    @depth_func.setter
    def depth_func(self, value):
        raise AssertionError("ViewModel must not modify the global depth function")

    def enable_only(self, flags):
        self.enabled = flags


class FakeUniform:
    def __init__(self):
        self.value = None

    def write(self, data):
        self.value = data


class FakeProgram:
    def __init__(self):
        self.uniforms = {"skin": FakeUniform(), "mvp": FakeUniform(), "light_level": FakeUniform()}

    def __getitem__(self, key):
        return self.uniforms[key]


class FakeTexture:
    def use(self, unit):
        self.unit = unit


class FakeVao:
    def __init__(self):
        self.calls = 0

    def render(self, *args, **kwargs):
        self.calls += 1


class FakeBuffer:
    def write(self, data):
        self.data = data


class FakeGL:
    DEPTH_TEST = 1
    BLEND = 2
    CULL_FACE = 8
    NOTHING = 0
    SRC_ALPHA = 3
    ONE_MINUS_SRC_ALPHA = 4
    TRIANGLES = 5


def main():
    vm = ViewModel.__new__(ViewModel)
    vm.ctx = FakeContext()
    vm._moderngl = FakeGL
    vm.skin_texture = FakeTexture()
    vm.atlas_texture = FakeTexture()
    vm.prog = FakeProgram()
    vm.item_block = None
    vm._hand_key = None
    vm.lag_yaw = 0.0
    vm.lag_pitch = 0.0
    vm.arm_vao, vm.overlay_vao, vm.item_vao = FakeVao(), FakeVao(), FakeVao()
    vm.arm_vbo = vm.overlay_vbo = vm.item_vbo = FakeBuffer()

    class Player:
        walk_phase = 0.0
        sneak_blend = 0.0
        vel = (0.0, 0.0, 0.0)
        on_ground = True

    vm.draw(Player(), 1280, 720, None)
    assert vm.arm_vao.calls == 1 and vm.overlay_vao.calls == 1 and vm.item_vao.calls == 0, "пустая рука: рисуется рука"
    assert vm.ctx.blend_func == (FakeGL.SRC_ALPHA, FakeGL.ONE_MINUS_SRC_ALPHA)
    assert vm.ctx.enabled == FakeGL.NOTHING, "после руки состояние GL сбрасывается"
    vm.draw(Player(), 1280, 720, 3, swing=1.0)
    assert vm.arm_vao.calls == 1 and vm.item_vao.calls == 1, "блок выбран: рисуется только блок"
    assert vm._anim["sw"] is not None and vm._anim["equip"] < 1.0, "взмах и подъём предмета запущены"
    print("[ok] рука с отсечением граней, пустая рука или блок, анимации запускаются")


if __name__ == "__main__":
    main()
