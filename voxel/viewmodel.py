"""3D-рука первого лица с UV-развёрткой Minecraft skin и предметом в руке."""
from __future__ import annotations

import base64
import io
import math
import os
import time

import numpy as np
from PIL import Image

from . import models
from .blocks import TILE_LUT
from .config import ROOT, RES

VERTEX_SHADER = """#version 330
uniform mat4 mvp;
in vec3 in_pos;
in vec2 in_uv;
out vec2 v_uv;
out vec3 v_local;
void main() {
    gl_Position = mvp * vec4(in_pos, 1.0);
    v_uv = in_uv;
    v_local = in_pos;
}
"""
FRAGMENT_SHADER = """#version 330
uniform sampler2D skin;
uniform float light_level;
in vec2 v_uv;
in vec3 v_local;
out vec4 f_color;
void main() {
    vec4 texel = texture(skin, v_uv);
    if (texel.a < 0.04) discard;
    vec3 n = normalize(cross(dFdx(v_local), dFdy(v_local)));
    float face = n.y > 0.5 ? 1.0 : (n.y < -0.5 ? 0.5 : (abs(n.z) > 0.5 ? 0.8 : 0.6));
    float light = clamp(light_level, 0.28, 1.0);
    f_color = vec4(texel.rgb * light * face, texel.a);
}
"""


def _uv_rect(x0, y0, x1, y1, size=64):
    return (x0 / size, 1.0 - y1 / size, x1 / size, 1.0 - y0 / size)


def build_arm_vertices(overlay=False):
    """Возвращает 36 вершин кубической руки: xyz + uv (5 float на вершину)."""
    hand = models.hand()                              # размеры правятся во вкладке «Модели» редактора
    hx, hy, hz = hand["overlay_half"] if overlay else hand["half"]
    yoff = 16 if overlay else 0
    faces = [
        # Передняя грань (видна игроку), задняя, боковые, верх и низ.
        (((-hx,-hy,hz),(hx,-hy,hz),(hx,hy,hz),(-hx,hy,hz)), (44,20+yoff,48,32+yoff)),
        (((hx,-hy,-hz),(-hx,-hy,-hz),(-hx,hy,-hz),(hx,hy,-hz)), (52,20+yoff,56,32+yoff)),
        (((hx,-hy,hz),(hx,-hy,-hz),(hx,hy,-hz),(hx,hy,hz)), (48,20+yoff,52,32+yoff)),
        (((-hx,-hy,-hz),(-hx,-hy,hz),(-hx,hy,hz),(-hx,hy,-hz)), (40,20+yoff,44,32+yoff)),
        (((-hx,hy,hz),(hx,hy,hz),(hx,hy,-hz),(-hx,hy,-hz)), (44,16+yoff,48,20+yoff)),
        (((-hx,-hy,-hz),(hx,-hy,-hz),(hx,-hy,hz),(-hx,-hy,hz)), (48,16+yoff,52,20+yoff)),
    ]
    out = []
    for corners, rect in faces:
        u0, v0, u1, v1 = _uv_rect(*rect)
        uvs = ((u0,v0),(u1,v0),(u1,v1),(u0,v1))
        for index in (0,1,2,0,2,3):
            out.extend((*corners[index], *uvs[index]))
    return np.asarray(out, dtype=np.float32).reshape((-1, 5))


def _tile_uv(tile):
    row, col = divmod(int(tile), 8)
    pad = 0.65 / 128.0
    u0, u1 = col / 8.0 + pad, (col + 1) / 8.0 - pad
    v1, v0 = 1.0 - row / 8.0 - pad, 1.0 - (row + 1) / 8.0 + pad
    return u0, u1, v0, v1


def _cube_vertices(tile):
    """Куб предмета. tile — номер тайла (все грани) либо 6 номеров: +z, -z, +x, -x, верх, низ."""
    tiles = tuple(int(t) for t in tile) if hasattr(tile, "__len__") else (int(tile),) * 6
    x = y = z = 0.105
    faces = [
        (((-x,-y,z),(x,-y,z),(x,y,z),(-x,y,z))),
        (((x,-y,-z),(-x,-y,-z),(-x,y,-z),(x,y,-z))),
        (((x,-y,z),(x,-y,-z),(x,y,-z),(x,y,z))),
        (((-x,-y,-z),(-x,-y,z),(-x,y,z),(-x,y,-z))),
        (((-x,y,z),(x,y,z),(x,y,-z),(-x,y,-z))),
        (((-x,-y,-z),(x,-y,-z),(x,-y,z),(-x,-y,z))),
    ]
    out = []
    for corners, t in zip(faces, tiles):
        u0, u1, v0, v1 = _tile_uv(t)
        uv = ((u0,v0),(u1,v0),(u1,v1),(u0,v1))
        for index in (0,1,2,0,2,3):
            out.extend((*corners[index], *uv[index]))
    return np.asarray(out, dtype=np.float32).reshape((-1, 5))


def block_face_tiles(block):
    """Тайлы граней блока в порядке куба предмета: +z, -z, +x, -x, верх, низ."""
    row = TILE_LUT[int(block)]
    return (int(row[4]), int(row[5]), int(row[0]), int(row[1]), int(row[2]), int(row[3]))


def _translation(x, y, z):
    m = np.eye(4, dtype=np.float32)
    m[:3, 3] = (x, y, z)
    return m


def _rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1,0,0,0],[0,c,-s,0],[0,s,c,0],[0,0,0,1]], dtype=np.float32)


def _rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c,-s,0,0],[s,c,0,0],[0,0,1,0],[0,0,0,1]], dtype=np.float32)


def _rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c,0,s,0],[0,1,0,0],[-s,0,c,0],[0,0,0,1]], dtype=np.float32)


def _scale(k):
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = m[1, 1] = m[2, 2] = k
    return m


def _projection(aspect, fov=75.0):
    near, far = 0.08, 600.0
    f = 1.0 / math.tan(math.radians(float(fov)) / 2.0)
    p = np.zeros((4,4), dtype=np.float32)
    p[0,0], p[1,1] = f / max(0.1, aspect), f
    p[2,2], p[2,3] = (far + near) / (near - far), 2 * far * near / (near - far)
    p[3,2] = -1.0
    return p


class ViewModel:
    def __init__(self, ctx, atlas_texture, skin_path=None):
        import moderngl
        self.ctx = ctx
        self.atlas_texture = atlas_texture
        self._moderngl = moderngl
        self.prog = ctx.program(vertex_shader=VERTEX_SHADER, fragment_shader=FRAGMENT_SHADER)
        self.prog["skin"].value = 0
        self.skin_texture = None
        self.skin_path = ""
        self.skin_legacy = False
        self.skin_png_b64 = ""
        self.follow_yaw = None
        self.follow_pitch = None
        self.lag_yaw = 0.0
        self.lag_pitch = 0.0
        self._hand_key = None
        self.arm_vbo = ctx.buffer(build_arm_vertices(False).tobytes())
        self.arm_vao = ctx.vertex_array(self.prog, [(self.arm_vbo, "3f 2f", "in_pos", "in_uv")])
        self.overlay_vbo = ctx.buffer(build_arm_vertices(True).tobytes())
        self.overlay_vao = ctx.vertex_array(self.prog, [(self.overlay_vbo, "3f 2f", "in_pos", "in_uv")])
        self.item_vbo = ctx.buffer(_cube_vertices(1).tobytes())
        self.item_vao = ctx.vertex_array(self.prog, [(self.item_vbo, "3f 2f", "in_pos", "in_uv")])
        self.item_block = None
        self.fallback_skin = os.path.join(RES, "resources", "default_skin.png")
        self.reload_skin(skin_path or os.path.join(ROOT, "skin.png"))

    def reload_skin(self, path=None, strict=False):
        candidates = []
        if path:
            candidates.append(os.path.abspath(os.path.expanduser(str(path))))
            if not strict:
                candidates.extend((os.path.join(ROOT, "skin.png"), self.fallback_skin))
        else:
            candidates.extend((os.path.join(ROOT, "skin.png"), self.fallback_skin))
        loaded = None
        used = ""
        for candidate in candidates:
            if not os.path.isfile(candidate):
                continue
            try:
                image = Image.open(candidate).convert("RGBA")
                if image.size not in ((64, 64), (64, 32)):
                    continue
                self.skin_legacy = image.size == (64, 32)
                if self.skin_legacy:
                    canvas = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
                    canvas.paste(image, (0, 0))
                    image = canvas
                loaded = image
                used = candidate
                break
            except (OSError, ValueError):
                continue
        if loaded is None:
            if path and strict:
                raise ValueError(f"Не удалось открыть Minecraft-скин PNG: {path}")
            raise RuntimeError("Не удалось загрузить текстуру скина Acrylic")
        data = np.asarray(loaded, dtype=np.uint8)[::-1].copy()
        png = io.BytesIO()
        loaded.save(png, format="PNG", optimize=True)
        png_bytes = png.getvalue()
        if len(png_bytes) > 16_384:
            # A Minecraft skin is only 4,096 pixels; palette PNG keeps it compact
            # enough to fit safely in the server's initial player-list packet.
            compact = loaded.quantize(colors=256, method=Image.Quantize.FASTOCTREE)
            packed = io.BytesIO()
            compact.save(packed, format="PNG", optimize=True)
            png_bytes = packed.getvalue()
        self.skin_png_b64 = base64.b64encode(png_bytes).decode("ascii") if len(png_bytes) <= 16_384 else ""
        tex = self.ctx.texture((64, 64), 4, data.tobytes(), alignment=1)
        tex.filter = (self._moderngl.NEAREST, self._moderngl.NEAREST)
        tex.repeat_x = False
        tex.repeat_y = False
        old = self.skin_texture
        self.skin_texture = tex
        self.skin_path = used
        if old is not None:
            old.release()
        return used

    def update(self, player, dt):
        """Smoothly let the first-person arm lag a little behind camera turns."""
        dt = max(0.0, min(0.1, float(dt)))
        yaw = float(player.yaw)
        pitch = float(player.pitch)
        if self.follow_yaw is None:
            self.follow_yaw, self.follow_pitch = yaw, pitch
            self.lag_yaw = self.lag_pitch = 0.0
            return
        dyaw = (yaw - self.follow_yaw + math.pi) % math.tau - math.pi
        blend = 1.0 - math.exp(-dt * 9.0)
        self.follow_yaw += dyaw * blend
        self.follow_pitch += (pitch - self.follow_pitch) * blend
        self.lag_yaw = max(-0.16, min(0.16, (yaw - self.follow_yaw + math.pi) % math.tau - math.pi))
        self.lag_pitch = max(-0.12, min(0.12, pitch - self.follow_pitch))

    SWING_TIME = 0.30          # длительность взмаха, с (как в Minecraft ~6 тиков)
    EQUIP_TIME = 0.22          # подъём предмета при смене слота

    def _animate(self, player, swing, held, dt):
        """Состояние анимаций руки: взмах 0..1, подъём предмета, покачивание при ходьбе, дыхание."""
        a = getattr(self, "_anim", None)
        if a is None:
            a = self._anim = {"sw": None, "equip": 1.0, "held": held, "amt": 0.0, "t": 0.0}
        a["t"] += dt
        if a["sw"] is not None:
            a["sw"] += dt / self.SWING_TIME
            if a["sw"] >= 1.0:
                a["sw"] = None
        if a["sw"] is None and float(swing) >= 0.55:       # удар/установка/копание запускает новый взмах
            a["sw"] = 0.0
        if held != a["held"]:                               # смена слота: предмет «опускается» и поднимается заново
            a["held"], a["equip"] = held, 0.0
        a["equip"] = min(1.0, a["equip"] + dt / self.EQUIP_TIME)
        vel = getattr(player, "vel", None)
        speed = math.hypot(float(vel[0]), float(vel[2])) if vel is not None else 0.0
        walking = speed > 0.4 and bool(getattr(player, "on_ground", True)) and bool(getattr(player, "view_bob_enabled", True))
        target = min(1.0, speed / 4.4) if walking else 0.0
        a["amt"] += (target - a["amt"]) * min(1.0, dt * 9.0)
        return a

    @staticmethod
    def block_matrix(s, equip, bx, by, roll, crouch):
        """Блок в руке как в Minecraft: правый нижний угол, поворот 45°, взмах вперёд-вниз."""
        sq = math.sqrt(s)
        e = 1.0 - (1.0 - equip) ** 2
        m = _translation(-0.4 * math.sin(sq * math.pi), 0.2 * math.sin(sq * 2 * math.pi), -0.2 * math.sin(s * math.pi))
        m = m @ _translation(0.50 + bx, -0.36 + by - 0.6 * (1.0 - e) - 0.04 * crouch, -0.80)
        m = m @ _rot_y(math.radians(45.0)) @ _rot_z(roll)
        f, fb = math.sin(s * s * math.pi), math.sin(sq * math.pi)
        m = m @ _rot_y(math.radians(f * -20.0)) @ _rot_z(math.radians(fb * -20.0)) @ _rot_x(math.radians(fb * -80.0))
        return m @ _scale(0.36 / 0.21)

    @staticmethod
    def arm_matrix(s, equip, bx, by, roll, crouch):
        """Пустая рука: идёт снизу справа к центру кадра, при взмахе пересекает экран слева направо."""
        sq = math.sqrt(s)
        e = 1.0 - (1.0 - equip) ** 2
        m = _translation(-0.24 * math.sin(sq * math.pi), 0.2 * math.sin(sq * 2 * math.pi), -0.32 * math.sin(s * math.pi))
        m = m @ _translation(0.50 + bx, -0.37 + by - 0.6 * (1.0 - e) - 0.04 * crouch, -0.66)
        f, fb = math.sin(s * s * math.pi), math.sin(sq * math.pi)
        return (m @ _rot_y(math.radians(14.0 + fb * 22.0)) @ _rot_x(math.radians(108.0 - fb * 30.0))
                @ _rot_z(math.radians(-6.0 - f * 14.0) + roll))

    def draw(self, player, width, height, held_block, swing=0.0, fov=75.0, light_level=1.0):
        if self.skin_texture is None:
            return
        ctx, gl = self.ctx, self._moderngl
        now = time.perf_counter()
        last = getattr(self, "_t_last", None)
        self._t_last = now
        dt = max(0.0, min(0.1, now - last)) if last is not None else 1.0 / 60.0
        held = int(held_block) if held_block is not None and 0 < int(held_block) < len(TILE_LUT) else 0
        a = self._animate(player, swing, held, dt)
        # Как в Minecraft: рука и блок рисуются поверх мира без теста глубины (стены не «съедают» их), а
        # отсечение задних граней убирает внутренние стороны — раньше они просвечивали «руку изнутри».
        ctx.enable_only(gl.BLEND | gl.CULL_FACE)
        ctx.blend_func = (gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA)
        try:
            self.prog["skin"].value = 0
            self.prog["light_level"].value = max(0.28, min(1.0, float(light_level)))
            phase = float(getattr(player, "walk_phase", 0.0))
            crouch = max(0.0, min(1.0, float(getattr(player, "sneak_blend", 0.0))))
            sprint = max(0.0, min(1.0, float(getattr(player, "sprint_blend", 0.0))))
            amt = a["amt"]
            gain = 1.0 + 0.45 * sprint
            bx = math.sin(phase) * 0.020 * amt * gain
            by = -abs(math.sin(phase)) * 0.026 * amt * gain + math.sin(a["t"] * 1.7) * 0.004 - 0.018 * sprint
            roll = math.sin(phase) * 0.035 * amt + math.sin(a["t"] * 1.3) * 0.012
            s = a["sw"] if a["sw"] is not None else 0.0
            lag = _rot_y(float(getattr(self, "lag_yaw", 0.0)) * 0.72) @ _rot_x(-float(getattr(self, "lag_pitch", 0.0)) * 0.62)
            projection = _projection(width / max(1, height), fov)
            hd = models.hand()                          # смещение/поворот/масштаб правятся в редакторе (вкладка Models)
            key = (tuple(hd["half"]), tuple(hd["overlay_half"]))
            if key != self._hand_key:                   # размеры руки изменились — пересобираем меш на лету
                if self._hand_key is not None:
                    self.arm_vbo.write(build_arm_vertices(False).tobytes())
                    self.overlay_vbo.write(build_arm_vertices(True).tobytes())
                self._hand_key = key
            if held:
                # Блок выбран — рисуется только блок (рука скрыта), грани с текстурами верха/боков/низа.
                if self.item_block != held:
                    self.item_vbo.write(_cube_vertices(block_face_tiles(held)).tobytes())
                    self.item_block = held
                self.atlas_texture.use(0)
                model = lag @ self.block_matrix(s, a["equip"], bx, by, roll, crouch)
                self.prog["mvp"].write((projection @ model).T.astype("f4").tobytes())
                self.item_vao.render(gl.TRIANGLES, vertices=36)
            elif hd.get("visible", True):
                px, py, pz = hd["pos"]
                rx, ry, rz = (math.radians(v) for v in hd["rot"])
                self.skin_texture.use(0)
                model = (lag @ _translation(px, py, pz) @ self.arm_matrix(s, a["equip"], bx, by, roll, crouch)
                         @ _rot_y(ry) @ _rot_z(rz) @ _rot_x(rx) @ _scale(hd["scale"]))
                self.prog["mvp"].write((projection @ model).T.astype("f4").tobytes())
                self.arm_vao.render(gl.TRIANGLES, vertices=36)
                self.overlay_vao.render(gl.TRIANGLES, vertices=36)      # внешний слой рукава чуть больше — без z-fighting
        finally:
            ctx.enable_only(gl.NOTHING)

    def release(self):
        for item in (self.arm_vao, self.arm_vbo, self.overlay_vao, self.overlay_vbo,
                     self.item_vao, self.item_vbo, self.skin_texture, self.prog):
            if item is not None:
                item.release()
