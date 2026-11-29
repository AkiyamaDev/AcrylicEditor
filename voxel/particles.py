"""Частицы при разрушении блоков: кусочки текстуры блока, гравитация, отскок."""
import math

import numpy as np

from .blocks import ATLAS_GRID, SOLID, TILE_LUT, EMIT_LVL, GRASS, DIRT, TORCH
from .config import H

try:
    import moderngl
except ImportError:                      # для headless-тестов
    moderngl = None


class ParticleSim:
    MAX = 320

    def __init__(self):
        M = self.MAX
        self.n = 0
        self.pos = np.zeros((M, 3))
        self.vel = np.zeros((M, 3))
        self.life = np.zeros(M)
        self.max_life = np.ones(M)
        self.size = np.zeros(M)
        self.uv = np.zeros((M, 4))        # u0, v_bottom, u1, v_top
        self.light = np.ones(M)
        self.rng = np.random.default_rng()

    def burst(self, world, x, y, z, block, count, daylight):
        count = min(count, self.MAX - self.n)
        if count <= 0:
            return
        rng, i = self.rng, self.n
        j = i + count
        self.pos[i:j] = np.array([x, y, z]) + rng.random((count, 3)) * 0.8 + 0.1
        v = rng.normal(0, 1, (count, 3))
        v[:, 1] = np.abs(v[:, 1]) * 1.6 + 1.5
        self.vel[i:j] = v * np.array([1.6, 1.0, 1.6])
        self.max_life[i:j] = 0.6 + rng.random(count) * 0.7
        self.life[i:j] = self.max_life[i:j]
        self.size[i:j] = 0.05 + rng.random(count) * 0.06
        tile = int(TILE_LUT[block, 0])
        if block == GRASS and rng.random() < 0.5:
            tile = int(TILE_LUT[DIRT, 0])
        r, c = divmod(tile, ATLAS_GRID)
        if block == TORCH:
            ox, oy = rng.integers(6, 9, count), rng.integers(8, 12, count)
        else:
            ox, oy = rng.integers(0, 13, count), rng.integers(0, 13, count)
        self.uv[i:j, 0] = (c * 16 + ox) / (16 * ATLAS_GRID)
        self.uv[i:j, 2] = (c * 16 + ox + 3) / (16 * ATLAS_GRID)
        self.uv[i:j, 3] = 1.0 - (r * 16 + oy) / (16 * ATLAS_GRID)
        self.uv[i:j, 1] = 1.0 - (r * 16 + oy + 3) / (16 * ATLAS_GRID)
        if EMIT_LVL[block] > 0:
            lt = 1.0
        elif world.sky_exposed(int(x), int(y), int(z)):
            lt = 0.3 + 0.7 * daylight
        else:
            lt = 0.3
        self.light[i:j] = lt
        self.n = j

    def update(self, dt, world):
        n = self.n
        if n == 0:
            return
        self.life[:n] -= dt
        alive = self.life[:n] > 0
        if not alive.all():                              # сжимаем массив, убирая мёртвых
            idx = np.nonzero(alive)[0]
            m = len(idx)
            for arr in (self.pos, self.vel, self.life, self.max_life, self.size, self.uv, self.light):
                arr[:m] = arr[idx]
            self.n = n = m
            if n == 0:
                return
        self.vel[:n, 1] -= 20.0 * dt
        gb = world.get_block
        for i in range(n):
            p, v = self.pos[i], self.vel[i]
            for ax in (1, 0, 2):
                q = p[ax] + v[ax] * dt
                if math.floor(q) != math.floor(p[ax]):
                    t = p.copy()
                    t[ax] = q
                    if SOLID[gb(math.floor(t[0]), math.floor(t[1]), math.floor(t[2]))]:
                        v[ax] *= -0.35
                        if ax == 1:
                            v[0] *= 0.7
                            v[2] *= 0.7
                        continue
                p[ax] = q
            if p[1] < -5 or p[1] > H + 40:
                self.life[i] = 0

    def build_vertices(self, cam, right, up):
        """Билборды: 4 вершины на частицу, по 7 float (pos3 uv2 light alpha)."""
        n = self.n
        sz = self.size[:n, None, None]
        corners = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]], np.float64)
        P = (self.pos[:n, None, :] - cam) + (corners[None, :, 0:1] * right + corners[None, :, 1:2] * up) * sz
        V = np.empty((n, 4, 7), np.float32)
        V[:, :, 0:3] = P
        u0, vb, u1, vt = (self.uv[:n, k] for k in range(4))
        V[:, :, 3] = np.stack([u0, u1, u1, u0], axis=1)
        V[:, :, 4] = np.stack([vb, vb, vt, vt], axis=1)
        V[:, :, 5] = self.light[:n, None]
        V[:, :, 6] = np.clip(self.life[:n] / np.minimum(self.max_life[:n], 0.35), 0, 1)[:, None]
        return V.reshape(-1, 7)


P_VS = """#version 330
uniform mat4 mvp;
in vec3 in_pos; in vec2 in_uv; in float in_light; in float in_alpha;
out vec2 v_uv; out float v_light; out float v_alpha;
void main() { gl_Position = mvp * vec4(in_pos, 1.0); v_uv = in_uv; v_light = in_light; v_alpha = in_alpha; }
"""
P_FS = """#version 330
uniform sampler2D atlas;
in vec2 v_uv; in float v_light; in float v_alpha;
out vec4 f_color;
void main() {
    vec4 t = texture(atlas, v_uv);
    if (t.a < 0.5) discard;
    f_color = vec4(t.rgb * v_light, v_alpha);
}
"""


class ParticleSystem(ParticleSim):
    def __init__(self, ctx, atlas_tex):
        super().__init__()
        self.ctx, self.atlas = ctx, atlas_tex
        self.prog = ctx.program(vertex_shader=P_VS, fragment_shader=P_FS)
        self.prog["atlas"].value = 0
        self.vbo = ctx.buffer(reserve=self.MAX * 4 * 7 * 4)
        idx = (np.array([0, 1, 2, 0, 2, 3], np.uint32)[None, :] + np.arange(self.MAX, dtype=np.uint32)[:, None] * 4)
        self.ibo = ctx.buffer(idx.reshape(-1).tobytes())
        self.vao = ctx.vertex_array(self.prog, [(self.vbo, "3f 2f 1f 1f", "in_pos", "in_uv", "in_light", "in_alpha")],
                                    self.ibo)

    def draw(self, mvp_bytes, cam, right, up):
        if self.n == 0:
            return
        V = self.build_vertices(cam, right, up)
        self.vbo.write(V.tobytes())
        self.ctx.enable_only(moderngl.DEPTH_TEST | moderngl.BLEND)
        self.atlas.use(0)
        self.prog["mvp"].write(mvp_bytes)
        self.vao.render(moderngl.TRIANGLES, vertices=self.n * 6)
