"""Floating, rotating block drops with lightweight physics and batched rendering."""
from __future__ import annotations

import math

import numpy as np

from .blocks import TILE_LUT, SOLID, WATER, LAVA
from .frustum import in_view_frustum

DROP_VS = """#version 330
uniform mat4 mvp;
in vec3 in_pos; in vec2 in_uv;
out vec2 v_uv; out float v_dist;
void main(){ gl_Position=mvp*vec4(in_pos,1.0); v_uv=in_uv; v_dist=length(in_pos); }
"""
DROP_FS = """#version 330
uniform sampler2D atlas; uniform vec3 fog_color; uniform float fog_start; uniform float fog_end;
in vec2 v_uv; in float v_dist; out vec4 f_color;
void main(){ vec4 t=texture(atlas,v_uv); if(t.a<0.5) discard;
 float f=clamp((v_dist-fog_start)/(fog_end-fog_start),0.0,1.0); f=f*f*(3.0-2.0*f);
 f_color=vec4(mix(t.rgb,fog_color,f),t.a); }
"""

# 6 faces, 2 triangles per face. UVs are rebuilt per block using its atlas tile.
_FACE_CORNERS = (
    ((-1,-1, 1),( 1,-1, 1),( 1, 1, 1),(-1, 1, 1)),
    (( 1,-1,-1),(-1,-1,-1),(-1, 1,-1),( 1, 1,-1)),
    (( 1,-1, 1),( 1,-1,-1),( 1, 1,-1),( 1, 1, 1)),
    ((-1,-1,-1),(-1,-1, 1),(-1, 1, 1),(-1, 1,-1)),
    ((-1, 1, 1),( 1, 1, 1),( 1, 1,-1),(-1, 1,-1)),
    ((-1,-1,-1),( 1,-1,-1),( 1,-1, 1),(-1,-1, 1)),
)
_TRI = (0, 1, 2, 0, 2, 3)


class Drop:
    __slots__ = ("block", "pos", "vel", "count", "age", "rotation", "spin")
    def __init__(self, block, pos, count=1, velocity=None):
        self.block = int(block)
        self.pos = np.asarray(pos, dtype=np.float64).copy()
        if velocity is None:
            self.vel = np.array([np.random.uniform(-1.0, 1.0), 1.7,
                                 np.random.uniform(-1.0, 1.0)], dtype=np.float64)
        else:
            self.vel = np.asarray(velocity, dtype=np.float64).copy()
        self.count = max(1, int(count))
        self.age = 0.0
        self.rotation = float(np.random.uniform(0.0, math.tau))
        self.spin = float(np.random.choice((-1.0, 1.0)) * np.random.uniform(1.5, 3.2))


class ItemDrops:
    def __init__(self, ctx, atlas):
        import moderngl
        self.ctx, self.atlas, self.gl = ctx, atlas, moderngl
        self.program = ctx.program(vertex_shader=DROP_VS, fragment_shader=DROP_FS)
        self.program["atlas"].value = 0
        self.capacity = 256 * 36 * 5 * 4
        self.vbo = ctx.buffer(reserve=self.capacity)
        self.vao = ctx.vertex_array(self.program, [(self.vbo, "3f 2f", "in_pos", "in_uv")])
        self.items: list[Drop] = []

    def clear(self):
        self.items.clear()

    def spawn(self, block, pos, count=1, velocity=None):
        """Keep single blocks as separate rotating cubes; merge only multi-item stacks."""
        count = max(1, int(count))
        if count == 1:
            self.items.append(Drop(block, pos, 1, velocity))
            return
        for item in self.items:
            if item.block == int(block) and np.linalg.norm(item.pos - np.asarray(pos)) < 0.45 and item.count < 64:
                amount = min(64 - item.count, max(1, int(count)))
                item.count += amount
                count -= amount
                if count <= 0:
                    return
        while count > 0:
            amount = min(64, int(count))
            self.items.append(Drop(block, pos, amount, velocity))
            count -= amount

    def serialize(self):
        return [{"block": d.block, "pos": [round(float(v), 4) for v in d.pos],
                 "vel": [round(float(v), 4) for v in d.vel], "count": d.count,
                 "age": round(d.age, 3), "rotation": round(d.rotation, 3),
                 "spin": round(d.spin, 3)} for d in self.items]

    def load(self, rows):
        self.items.clear()
        if not isinstance(rows, list):
            return
        for row in rows[:512]:
            try:
                block, pos = int(row["block"]), row["pos"]
                if not 0 < block < len(TILE_LUT) or len(pos) != 3:
                    continue
                d = Drop(block, pos, max(1, min(64, int(row.get("count", 1)))))
                vel = row.get("vel", (0, 0, 0))
                if len(vel) == 3:
                    d.vel[:] = [float(v) for v in vel]
                d.age = max(0.0, float(row.get("age", 0.0)))
                d.rotation = float(row.get("rotation", 0.0))
                d.spin = float(row.get("spin", d.spin))
                self.items.append(d)
            except (ValueError, TypeError, KeyError, OverflowError):
                continue

    def update(self, dt, world, player_pos, collect):
        keep = []
        for d in self.items:
            d.age += dt
            d.rotation = (d.rotation + d.spin * dt) % (math.tau)
            d.vel[1] -= 12.0 * dt
            # Small fixed substeps avoid tunnelling through one-block floors.
            steps = max(1, min(4, int(math.ceil(dt / 0.025))))
            step = dt / steps
            for _ in range(steps):
                for axis in (1, 0, 2):
                    old = d.pos[axis]
                    proposed = old + d.vel[axis] * step
                    if math.floor(proposed) != math.floor(old):
                        test = d.pos.copy()
                        test[axis] = proposed
                        bx, by, bz = math.floor(test[0]), math.floor(test[1]), math.floor(test[2])
                        block = world.get_block(bx, by, bz)
                        if SOLID[block]:
                            if axis == 1:
                                d.vel[1] = abs(d.vel[1]) * 0.22
                                d.vel[0] *= 0.72
                                d.vel[2] *= 0.72
                            else:
                                d.vel[axis] *= -0.24
                            continue
                    d.pos[axis] = proposed
            if d.age >= 300.0 or d.pos[1] < -10:
                continue
            pickup_target = np.asarray(player_pos, dtype=np.float64) + np.array([0.0, 0.85, 0.0])
            delta = pickup_target - d.pos
            distance = float(np.linalg.norm(delta))
            # Items gently pull toward the player in pickup range, like Minecraft.
            if 1e-5 < distance < 2.8:
                d.vel += (delta / distance) * (12.0 * dt)
            if distance < 1.65:
                remaining = collect(d.block, d.count)
                d.count = max(0, int(remaining))
                if d.count <= 0:
                    continue
            keep.append(d)
        self.items = keep

    @staticmethod
    def _vertices(items, cam):
        if not items:
            return np.zeros((0, 5), np.float32)
        out = []
        for d in items:
            a, c = d.rotation, math.cos(d.rotation)
            s = math.sin(d.rotation)
            scale = 0.20
            center = d.pos - cam
            for face, corners in enumerate(_FACE_CORNERS):
                tile = int(TILE_LUT[d.block, face])
                row, col = divmod(tile, 8)
                u0, u1 = col / 8 + 0.002, (col + 1) / 8 - 0.002
                v0, v1 = 1 - row / 8 - 0.002, 1 - (row + 1) / 8 + 0.002
                uv = ((u0,v0),(u1,v0),(u1,v1),(u0,v1))
                for k in _TRI:
                    x, y, z = corners[k]
                    rx, rz = x*c - z*s, x*s + z*c
                    out.append((center[0] + rx*scale, center[1] + y*scale,
                                 center[2] + rz*scale, *uv[k]))
        return np.asarray(out, dtype=np.float32)

    def draw(self, mvp_bytes, cam, fog, fog_start, fog_end, forward=None,
             max_distance=64.0, fov=75.0, aspect=16.0 / 9.0):
        if not self.items:
            return
        visible = self.items
        if forward is not None:
            visible = []
            for item in self.items:
                delta = item.pos - cam
                distance = float(np.linalg.norm(delta))
                if distance > max_distance:
                    continue
                if in_view_frustum(delta, forward, aspect, fov,
                                   horizontal_radius=0.35, vertical_radius=0.35):
                    visible.append(item)
        if not visible:
            return
        v = self._vertices(visible, cam)
        raw = v.tobytes()
        if len(raw) > self.capacity:
            self.capacity = max(len(raw), self.capacity * 2)
            self.vbo.orphan(self.capacity)
        self.vbo.write(raw)
        gl = self.gl
        self.ctx.enable_only(gl.DEPTH_TEST | gl.CULL_FACE)
        self.atlas.use(0)
        pr = self.program
        pr["mvp"].write(mvp_bytes)
        pr["fog_color"].value = tuple(float(x) for x in fog)
        pr["fog_start"].value = float(fog_start)
        pr["fog_end"].value = float(fog_end)
        self.vao.render(gl.TRIANGLES, vertices=len(v))

    def release(self):
        self.vao.release()
        self.vbo.release()
        self.program.release()
