"""Рендер мира: шейдеры, меши чанков, фоновая сборка, отсечение, туман."""
import logging
import heapq
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import moderngl
import numpy as np

from .atlas import make_atlas
from .blocks import EMIT_LVL
from .config import CS, H, RES
from .mesher import build_chunk_mesh_versioned

LOG = logging.getLogger("pyvoxel")

VERT_SRC = """#version 330
uniform mat4 mvp; uniform vec3 offset; uniform float daylight;
in vec3 in_pos; in vec2 in_uv; in float in_sky; in float in_blk; in float in_shade; in vec3 in_tint;
out vec2 v_uv; out vec3 v_light; out float v_dist;
void main() {
    vec3 p = in_pos + offset;
    gl_Position = mvp * vec4(p, 1.0);
    v_uv = in_uv;
    v_dist = length(p);
    float s = pow(0.8, 15.0 - in_sky);
    float b = pow(0.8, 15.0 - in_blk);
    vec3 skyc = s * mix(vec3(0.16, 0.19, 0.38), vec3(1.0, 0.99, 0.96), daylight);
    vec3 blkc = b * in_tint;
    v_light = max(max(skyc, blkc), vec3(0.04)) * in_shade;
}
"""
with open(os.path.join(RES, "resources", "season.glsl"), encoding="utf-8") as _shader:
    SEASON_SRC = _shader.read()

FRAG_SRC = """#version 330
uniform sampler2D atlas;
uniform vec3 foliage; uniform float winter;
""" + SEASON_SRC + """
uniform vec3 fog_color; uniform float fog_start; uniform float fog_end; uniform float alpha_mul;
in vec2 v_uv; in vec3 v_light; in float v_dist;
out vec4 f_color;
void main() {
    vec4 t = texture(atlas, v_uv);
    if (t.a < 0.5) discard;
    vec2 gridUV = vec2(v_uv.x, 1.0 - v_uv.y) * 8.0;
    ivec2 cell = ivec2(floor(gridUV));
    vec3 c = seasonalColor(t.rgb, cell.y * 8 + cell.x, fract(gridUV), foliage, winter) * v_light;
    float f = clamp((v_dist - fog_start) / (fog_end - fog_start), 0.0, 1.0);
    c = mix(c, fog_color, f * f * (3.0 - 2.0 * f));
    float tile_id = float(cell.y * 8 + cell.x);
    float material_alpha = (tile_id > 33.5 && tile_id < 34.5) ? 1.0 : alpha_mul;
    f_color = vec4(c, t.a * material_alpha);
}
"""
LINE_VS = """#version 330
uniform mat4 mvp; uniform vec3 offset;
in vec3 in_pos;
void main() { gl_Position = mvp * vec4(in_pos + offset, 1.0); }
"""
LINE_FS = """#version 330
out vec4 f_color;
void main() { f_color = vec4(0.0, 0.0, 0.0, 0.8); }
"""


class GLMesh:
    __slots__ = ("vbo", "ibo", "vao")

    def __init__(self, ctx, prog, verts, idx):
        self.vbo = ctx.buffer(np.ascontiguousarray(verts, np.float32).tobytes())
        self.ibo = ctx.buffer(np.ascontiguousarray(idx, np.uint32).tobytes())
        self.vao = ctx.vertex_array(prog, [(self.vbo, "3f 2f 1f 1f 1f 3f", "in_pos", "in_uv", "in_sky",
                                            "in_blk", "in_shade", "in_tint")], self.ibo)

    def release(self):
        self.vao.release()
        self.vbo.release()
        self.ibo.release()


class ChunkMesh:
    __slots__ = ("opaque", "water", "version")

    def __init__(self, opaque, water, version):
        self.opaque, self.water, self.version = opaque, water, version

    def release(self):
        for m in (self.opaque, self.water):
            if m is not None:
                m.release()


def _cube_edges():
    pts = []
    for i in range(8):
        for j in range(i + 1, 8):
            if bin(i ^ j).count("1") == 1:
                for n in (i, j):
                    c = [(n >> 2) & 1, (n >> 1) & 1, n & 1]
                    pts.append([(-0.003 if v == 0 else 1.003) for v in c])
    return np.array(pts, np.float32)


class WorldRenderer:
    def __init__(self, ctx, world, rd):
        self.ctx, self.world, self.rd = ctx, world, rd
        self.prog = ctx.program(vertex_shader=VERT_SRC, fragment_shader=FRAG_SRC)
        self.prog["atlas"].value = 0
        atlas = make_atlas()
        self.atlas_tex = ctx.texture((atlas.shape[1], atlas.shape[0]), 4, np.ascontiguousarray(atlas[::-1]).tobytes())
        self.atlas_tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        self.line_prog = ctx.program(vertex_shader=LINE_VS, fragment_shader=LINE_FS)
        self.cube_vao = ctx.vertex_array(self.line_prog, [(ctx.buffer(_cube_edges().tobytes()), "3f", "in_pos")])
        # Воркеры в основном гоняют numpy (он отпускает GIL). Интервал переключения потоков 5 мс по умолчанию
        # заставлял главный поток ждать GIL до 5 мс на каждый запрос — это и давало просадки FPS в полёте.
        try:
            sys.setswitchinterval(0.0005)
        except Exception:
            pass
        workers = min(8, max(2, (os.cpu_count() or 2) - 1))   # numpy отпускает GIL, потоки реально работают параллельно
        self.executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="acrylic-chunk")
        self.max_pending = workers * 2 + 2
        self.meshes: dict[tuple[int, int], ChunkMesh] = {}
        self.pending: dict[tuple[int, int], tuple] = {}
        self.remesh: set[tuple[int, int]] = set()

    def set_world(self, world):
        """Переключает рендерер на другой мир (одиночный <-> сервер): сбрасывает все меши и очереди."""
        for fut, _ in self.pending.values():
            fut.cancel()
        self.pending.clear()
        self.remesh.clear()
        self._cell = None
        for m in self.meshes.values():
            m.release()
        self.meshes.clear()
        self.world = world

    # ---------- чанки
    def _d2(self, k, pcx, pcz):
        return (k[0] - pcx) ** 2 + (k[1] - pcz) ** 2

    def update_chunks(self, pos, forward=None):
        """Планирование чанков. Дёшево: чистый Python без numpy в цикле, пересчёт набора видимых
        ключей только при смене чанка игрока; тяжёлое (генерация + меш) уходит в воркеры."""
        rd = self.rd
        pcx, pcz = math.floor(pos[0]) >> 4, math.floor(pos[2]) >> 4
        fx = fz = 0.0
        if forward is not None:
            fx, fz = float(forward[0]), float(forward[2])
            ln = math.hypot(fx, fz)
            if ln > 1e-8:
                fx, fz = fx / ln, fz / ln
            else:
                fx = fz = 0.0
        cell = (pcx, pcz, rd)
        if cell != getattr(self, "_cell", None):
            self._cell = cell
            lim = (rd + 2) ** 2
            for k in [k for k in self.meshes if self._d2(k, pcx, pcz) > lim]:
                self.meshes.pop(k).release()
            for k in [k for k in self.remesh if self._d2(k, pcx, pcz) > lim]:
                self.remesh.discard(k)
            for dx in range(-rd, rd + 1):
                for dz in range(-rd, rd + 1):
                    if dx * dx + dz * dz <= rd * rd + rd:
                        k = (pcx + dx, pcz + dz)
                        if k not in self.meshes and k not in self.pending:
                            self.remesh.add(k)
            lim2 = (rd + 3) ** 2
            with self.world.lock:
                stale = [k for k, ch in self.world.chunks.items()
                         if not ch.modified and self._d2(k, pcx, pcz) > lim2 and k not in self.pending]
                for k in stale:
                    self.world.chunks.pop(k, None)
        free = self.max_pending - len(self.pending)
        if self.remesh and free > 0:
            # Сначала чанки перед камерой, затем боковые и задние.
            def priority(k):
                dx, dz = k[0] - pcx, k[1] - pcz
                d = dx * dx + dz * dz
                return d - max(0.0, dx * fx + dz * fz) * 1.25
            for k in heapq.nsmallest(free, self.remesh, key=priority):
                if k in self.pending:
                    continue
                self.pending[k] = (self.executor.submit(build_chunk_mesh_versioned, self.world, k[0], k[1]), None)
                self.remesh.discard(k)

    def poll_meshes(self, pos, budget=0.0015, max_uploads=3):
        """Забирает готовые меши. Вызывается каждый кадр; загрузка на GPU ограничена по времени
        (~1.5 мс) и по числу, чтобы один кадр не превращался в «подвисание»."""
        if not self.pending:
            return
        pcx, pcz = math.floor(pos[0]) >> 4, math.floor(pos[2]) >> 4
        lim = (self.rd + 2) ** 2
        uploads = 0
        t0 = time.perf_counter()
        for k in list(self.pending):
            fut, _ = self.pending[k]
            if not fut.done():
                continue
            if uploads and (uploads >= max_uploads or time.perf_counter() - t0 > budget):
                break
            del self.pending[k]
            try:
                data, ver = fut.result()
            except Exception:
                LOG.exception("Ошибка сборки чанка %s", k)
                self._cell = None                   # пересчитать набор чанков
                continue
            ch = self.world.chunks.get(k)
            if ch is None or self._d2(k, pcx, pcz) > lim:
                self._cell = None
                continue
            if ch.version != ver:
                self.remesh.add(k)
                continue
            self.install_mesh(k, data, ver)
            uploads += 1

    def install_mesh(self, k, data, version):
        ov, oi, wv, wi = data
        old = self.meshes.pop(k, None)
        if old:
            old.release()
        op = GLMesh(self.ctx, self.prog, ov, oi) if len(oi) else None
        wa = GLMesh(self.ctx, self.prog, wv, wi) if len(wi) else None
        self.meshes[k] = ChunkMesh(op, wa, version)

    def edit_blocks(self, changes):
        """Мгновенно меняет блоки; тяжёлая пересборка мешей выполняется worker pool."""
        affected = set()
        normalized = [(int(x), int(y), int(z), int(new)) for x, y, z, new in changes]
        old_blocks = {(x, y, z): self.world.get_block(x, y, z) for x, y, z, _ in normalized}
        self.world.set_blocks(normalized)
        for x, y, z, new in normalized:
            old = old_blocks[(x, y, z)]
            cx, cz, lx, lz = x >> 4, z >> 4, x & 15, z & 15
            affected.add((cx, cz))
            reach = 15 if (EMIT_LVL[old] or EMIT_LVL[new]) else 1
            if lx < reach: affected.add((cx - 1, cz))
            if lx >= CS - reach: affected.add((cx + 1, cz))
            if lz < reach: affected.add((cx, cz - 1))
            if lz >= CS - reach: affected.add((cx, cz + 1))
            if lx < reach and lz < reach: affected.add((cx - 1, cz - 1))
            if lx < reach and lz >= CS - reach: affected.add((cx - 1, cz + 1))
            if lx >= CS - reach and lz < reach: affected.add((cx + 1, cz - 1))
            if lx >= CS - reach and lz >= CS - reach: affected.add((cx + 1, cz + 1))
        for k in affected:
            if k in self.meshes or k in self.pending:
                self.remesh.add(k)

    # ---------- отрисовка
    def draw(self, mvp, cam, daylight, fog, fog_start, fog_end, target, *,
             foliage=(0.28, 0.63, 0.23), winter=0.0):
        ctx, pr = self.ctx, self.prog
        mvp_bytes = mvp.T.astype("f4").tobytes()
        self.atlas_tex.use(0)
        pr["mvp"].write(mvp_bytes)
        pr["foliage"].value = tuple(float(c) for c in foliage)
        pr["winter"].value = float(winter)
        pr["daylight"].value = float(daylight)
        pr["fog_color"].value = tuple(float(c) for c in fog)
        pr["fog_start"].value = float(fog_start)
        pr["fog_end"].value = float(fog_end)

        planes = np.array([mvp[3] + mvp[0], mvp[3] - mvp[0], mvp[3] + mvp[1],
                           mvp[3] - mvp[1], mvp[3] + mvp[2], mvp[3] - mvp[2]])
        planes /= np.linalg.norm(planes[:, :3], axis=1)[:, None]
        items = []
        if self.meshes:
            keys = list(self.meshes.keys())
            org = np.array([[k[0] * CS - cam[0], -cam[1], k[1] * CS - cam[2]] for k in keys])
            # Точный тест AABB чанка (весь столб 0..H) против 6 плоскостей: берём вершину бокса,
            # наиболее удалённую в сторону нормали плоскости. Раньше проверялся только центр чанка
            # (на высоте H/2) с маленьким запасом, и на низких/высоких позициях чанки пропадали.
            nrm = planes[:, :3]
            lo = org
            hi = org + np.array([CS, H, CS])
            pv = np.where(nrm[None, :, :] >= 0.0, hi[:, None, :], lo[:, None, :])
            dist = np.einsum("kpc,pc->kp", pv, nrm) + planes[:, 3]
            vis = np.all(dist >= -0.5, axis=1)
            items = [(keys[i], org[i]) for i in np.nonzero(vis)[0]]

        ctx.enable_only(moderngl.DEPTH_TEST | moderngl.CULL_FACE)
        pr["alpha_mul"].value = 1.0
        for k, o in items:
            m = self.meshes[k].opaque
            if m is not None:
                pr["offset"].value = (float(o[0]), float(o[1]), float(o[2]))
                m.vao.render(moderngl.TRIANGLES)

        ctx.enable_only(moderngl.DEPTH_TEST | moderngl.BLEND)
        pr["alpha_mul"].value = 0.62
        transparent = [(k, o) for k, o in items if self.meshes[k].water is not None]
        transparent.sort(key=lambda it: -(it[1][0] ** 2 + it[1][2] ** 2))
        for k, o in transparent:
            m = self.meshes[k].water
            pr["offset"].value = (float(o[0]), float(o[1]), float(o[2]))
            m.vao.render(moderngl.TRIANGLES)

        if target is not None:
            ctx.enable_only(moderngl.DEPTH_TEST | moderngl.BLEND)
            self.line_prog["mvp"].write(mvp_bytes)
            self.line_prog["offset"].value = (float(target[0] - cam[0]), float(target[1] - cam[1]),
                                              float(target[2] - cam[2]))
            self.cube_vao.render(moderngl.LINES)
        return mvp_bytes

    def shutdown(self):
        try:
            self.executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:
            self.executor.shutdown(wait=False)
