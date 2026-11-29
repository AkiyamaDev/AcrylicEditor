"""Другие игроки в сетевой игре: плавное движение, модель из кубов (голова, тело, руки, ноги), ники над головой.
Геометрия строится на numpy (её можно проверить без OpenGL), рисование — один вызов на кадр."""
import base64
import colorsys
import hashlib
import io
import math
import os

from PIL import Image

import numpy as np

from . import models
from .config import RES
from .frustum import in_view_frustum

try:
    import moderngl
except ImportError:                      # для headless-тестов
    moderngl = None

VERT_SRC = """
#version 330
uniform mat4 mvp;
in vec3 in_pos; in vec3 in_col;
out vec3 v_col; out float v_dist;
void main() {
    gl_Position = mvp * vec4(in_pos, 1.0);
    v_col = in_col; v_dist = length(in_pos);
}
"""
FRAG_SRC = """
#version 330
uniform float daylight; uniform vec3 fog_color; uniform float fog_start; uniform float fog_end;
in vec3 v_col; in float v_dist;
out vec4 f_color;
void main() {
    vec3 c = v_col * mix(0.2, 1.0, daylight);
    float f = clamp((v_dist - fog_start) / (fog_end - fog_start), 0.0, 1.0);
    f_color = vec4(mix(c, fog_color, f * f * (3.0 - 2.0 * f)), 1.0);
}
"""

MAX_PLAYERS = 32
BOXES_PER_PLAYER = 8
FLOATS = 6
LIGHT = np.array([0.35, 0.85, 0.4]) / np.linalg.norm([0.35, 0.85, 0.4])
SKIN = (0.93, 0.73, 0.58)
EYE = (0.10, 0.11, 0.16)


def _template():
    pos, nrm = [], []
    for a in range(3):
        u, v = (a + 1) % 3, (a + 2) % 3
        for s in (-1.0, 1.0):
            quad = []
            for cu, cv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = [0.0, 0.0, 0.0]
                p[a], p[u], p[v] = s, float(cu), float(cv)
                quad.append(p)
            n = [0.0, 0.0, 0.0]
            n[a] = s
            for i in (0, 1, 2, 0, 2, 3):
                pos.append(quad[i])
                nrm.append(n)
    return np.array(pos), np.array(nrm)


TPL_P, TPL_N = _template()               # по 36 вершин на куб


SKIN_VS = """#version 330
uniform mat4 mvp;
in vec3 in_pos;
in vec2 in_uv;
out vec2 v_uv;
out float v_dist;
void main() {
    gl_Position = mvp * vec4(in_pos, 1.0);
    v_uv = in_uv;
    v_dist = length(in_pos);
}
"""
SKIN_FS = """#version 330
uniform sampler2D skin;
uniform float daylight;
uniform vec3 fog_color;
uniform float fog_start;
uniform float fog_end;
in vec2 v_uv;
in float v_dist;
out vec4 f_color;
void main() {
    vec4 texel = texture(skin, v_uv);
    if (texel.a < 0.04) discard;
    vec3 lit = texel.rgb * mix(0.25, 1.0, daylight);
    float f = clamp((v_dist - fog_start) / max(0.001, fog_end - fog_start), 0.0, 1.0);
    f_color = vec4(mix(lit, fog_color, f * f * (3.0 - 2.0 * f)), texel.a);
}
"""


def _skin_uv(rect):
    x0, y0, x1, y1 = rect
    return (x0 / 64.0, 1.0 - y1 / 64.0, x1 / 64.0, 1.0 - y0 / 64.0)


def _skin_box(center, half, rotation, mapping):
    """One Minecraft skin-mapped cuboid. Output vertex layout: xyz + uv."""
    x, y, z = (float(v) for v in half)
    faces = (
        # Minecraft model front faces the player's forward direction (-Z).
        ("front", ((x,-y,-z),(-x,-y,-z),(-x,y,-z),(x,y,-z))),
        ("back", ((-x,-y,z),(x,-y,z),(x,y,z),(-x,y,z))),
        ("right", ((x,-y,z),(x,-y,-z),(x,y,-z),(x,y,z))),
        ("left", ((-x,-y,-z),(-x,-y,z),(-x,y,z),(-x,y,-z))),
        ("top", ((-x,y,z),(x,y,z),(x,y,-z),(-x,y,-z))),
        ("bottom", ((-x,-y,-z),(x,-y,-z),(x,-y,z),(-x,-y,z))),
    )
    out = []
    for name, corners in faces:
        u0, v0, u1, v1 = _skin_uv(mapping[name])
        uvs = ((u0,v0),(u1,v0),(u1,v1),(u0,v1))
        for index in (0,1,2,0,2,3):
            point = np.asarray(corners[index], dtype=float)
            point = np.asarray(rotation, dtype=float) @ point + np.asarray(center, dtype=float)
            out.extend((float(point[0]), float(point[1]), float(point[2]), *uvs[index]))
    return np.asarray(out, dtype=np.float32).reshape((-1, 5))


def _layer(mapping, dy=0):
    if not dy:
        return mapping
    return {face: (rect[0], rect[1] + dy, rect[2], rect[3] + dy)
            for face, rect in mapping.items()}


HEAD_UV = {"right":(0,8,8,16), "front":(8,8,16,16), "left":(16,8,24,16),
           "back":(24,8,32,16), "top":(8,0,16,8), "bottom":(16,0,24,8)}
BODY_UV = {"right":(16,20,20,32), "front":(20,20,28,32), "left":(28,20,32,32),
           "back":(32,20,40,32), "top":(20,16,28,20), "bottom":(28,16,36,20)}
RLEG_UV = {"right":(0,20,4,32), "front":(4,20,8,32), "left":(8,20,12,32),
           "back":(12,20,16,32), "top":(4,16,8,20), "bottom":(8,16,12,20)}
LLEG_UV = {"right":(16,52,20,64), "front":(20,52,24,64), "left":(24,52,28,64),
           "back":(28,52,32,64), "top":(20,48,24,52), "bottom":(24,48,28,52)}
RARM_UV = {"right":(40,20,44,32), "front":(44,20,48,32), "left":(48,20,52,32),
           "back":(52,20,56,32), "top":(44,16,48,20), "bottom":(48,16,52,20)}
LARM_UV = {"right":(32,52,36,64), "front":(36,52,40,64), "left":(40,52,44,64),
           "back":(44,52,48,64), "top":(36,48,40,52), "bottom":(40,48,44,52)}
HEAD_OVERLAY_UV = {"right":(32,8,40,16), "front":(40,8,48,16), "left":(48,8,56,16),
                   "back":(56,8,64,16), "top":(40,0,48,8), "bottom":(48,0,56,8)}
BODY_OVERLAY_UV = {"right":(16,36,20,48), "front":(20,36,28,48), "left":(28,36,32,48),
                   "back":(32,36,40,48), "top":(20,32,28,36), "bottom":(28,32,36,36)}
RARM_OVERLAY_UV = {"right":(40,36,44,48), "front":(44,36,48,48), "left":(48,36,52,48),
                  "back":(52,36,56,48), "top":(44,32,48,36), "bottom":(48,32,52,36)}
RLEG_OVERLAY_UV = {"right":(0,36,4,48), "front":(4,36,8,48), "left":(8,36,12,48),
                  "back":(12,36,16,48), "top":(4,32,8,36), "bottom":(8,32,12,36)}
LLEG_OVERLAY_UV = {"right":(0,52,4,64), "front":(4,52,8,64), "left":(8,52,12,64),
                  "back":(12,52,16,64), "top":(4,48,8,52), "bottom":(8,48,12,52)}
LARM_OVERLAY_UV = {"right":(48,52,52,64), "front":(52,52,56,64), "left":(56,52,60,64),
                   "back":(60,52,64,64), "top":(52,48,56,52), "bottom":(56,48,60,52)}


UV_NAMES = {"HEAD": HEAD_UV, "BODY": BODY_UV, "RLEG": RLEG_UV, "LLEG": LLEG_UV, "RARM": RARM_UV, "LARM": LARM_UV,
            "HEAD_O": HEAD_OVERLAY_UV, "BODY_O": BODY_OVERLAY_UV, "RARM_O": RARM_OVERLAY_UV,
            "RLEG_O": RLEG_OVERLAY_UV, "LLEG_O": LLEG_OVERLAY_UV, "LARM_O": LARM_OVERLAY_UV}


HEAD_YAW_LIMIT = math.radians(90.0)   # голова может уйти от корпуса на 90° в каждую сторону (всего 180°), затем поворачивается корпус
RUN_SPEED = 5.6                       # скорость (блок/с), с которой чужой игрок считается бегущим


def wrap_angle(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def update_body_yaw(body, head, moving, dt, limit=HEAD_YAW_LIMIT):
    """Поворот корпуса: в покое стоит, пока голова не отвернулась на `limit`; при ходьбе плавно догоняет взгляд."""
    if moving:
        body += wrap_angle(head - body) * (1.0 - math.exp(-max(0.0, dt) * 10.0))
    d = wrap_angle(head - body)
    if abs(d) > limit:
        body = head - math.copysign(limit, d)
    return wrap_angle(body)


def build_skinned_player(origin, yaw=0.0, swing=0.0, crouch=0.0, legacy=False, pitch=0.0, held_block=0, attack=0.0, idle=0.0,
                         head_yaw=None, run=0.0):
    """Minecraft-style classic player mesh. 64x64 skins and legacy 64x32 skins are supported.
    Геометрия берётся из models.player() (layouts/models.json, правится во вкладке «Модели» редактора).
    yaw — поворот КОРПУСА, head_yaw — куда смотрит голова (None = как корпус), pitch > 0 — взгляд вверх.
    swing — фаза ходьбы (-1..1, размах рук и ног), attack — прогресс взмаха правой руки 0..1 (удар/установка блока),
    crouch 0..1 — присед (корпус наклоняется вперёд вокруг плеч, таз уходит назад), run 0..1 — бег (наклон, шире шаг),
    idle — время для лёгкого «дыхания» рук в покое."""
    spec = models.player()
    origin = np.asarray(origin, dtype=float)
    scale = float(spec["scale"])
    ry = rot_y(-float(yaw))
    crouch = max(0.0, min(1.0, float(crouch)))
    run = max(0.0, min(1.0, float(run))) * (1.0 - crouch)
    rel_head = 0.0 if head_yaw is None else wrap_angle(float(head_yaw) - float(yaw))
    pieces = []

    def add(center, half, rot, uv):
        local_center = np.asarray(center, dtype=float) * scale
        pieces.append(_skin_box(origin + ry @ local_center, np.asarray(half) * scale, ry @ rot, uv))

    attack = max(0.0, min(1.0, float(attack)))
    punch = math.sin(math.sqrt(attack) * math.pi) if attack > 0.0 else 0.0     # быстрый замах, плавный возврат

    # --- геометрия торса: плечи (верх) и таз (низ)
    body_part = next((q for q in spec["parts"] if q.get("kind") == "body" and q.get("enabled", True)), None)
    if body_part is not None:
        shoulder_y = body_part["center"][1] + body_part["half"][1]
        hip_y = body_part["center"][1] - body_part["half"][1]
    else:
        shoulder_y, hip_y = 1.35, 0.675
    torso_len = max(0.1, shoulder_y - hip_y)
    S = np.array([0.0, shoulder_y, 0.0])
    Hp = np.array([0.0, hip_y, 0.0])
    lean = 0.50 * crouch                                   # присед: корпус наклоняется вперёд вокруг ПЛЕЧ
    run_lean = 0.20 * run                                  # бег: корпус наклоняется вперёд вокруг таза
    Rc, Rr = rot_x(-lean), rot_x(-run_lean)                # отрицательный угол вокруг X = верх вперёд (-Z)
    drop_y = torso_len * (1.0 - math.cos(lean))            # плечи опускаются, таз остаётся на уровне ног
    leg_back = 0.8 * torso_len * math.sin(lean)            # ноги отходят назад под сместившийся таз

    def shift_pt(pt):                                      # точка на уровне плеч: только опускается при приседе
        return np.asarray(pt, dtype=float) - np.array([0.0, drop_y, 0.0])

    def crouch_pt(pt):                                     # точка торса: поворот вокруг плеч + опускание
        return shift_pt(S + Rc @ (np.asarray(pt, dtype=float) - S) + np.array([0.0, drop_y, 0.0]))

    def run_pt(pt):                                        # наклон верхней части при беге вокруг таза
        return Hp + Rr @ (np.asarray(pt, dtype=float) - Hp)

    def limb_rotation(q):
        """Ходьба/бег + взмах (рука со стороны предмета, +x) + лёгкое покачивание рук в покое."""
        is_arm = str(q.get("id", "")).startswith("arm")
        coef = float(q.get("swing", 0.0)) * (1.0 + (0.45 if is_arm else 0.30) * run)
        ang = swing * coef + (0.35 * run if is_arm else 0.0)   # на бегу руки чуть согнуты вперёд
        right_hand = is_arm and q["pivot"][0] > 0
        if right_hand and punch > 0.0:
            ang = ang * (1.0 - min(1.0, punch * 1.5)) + 1.55 * punch
        rot = rot_x(ang)
        if is_arm:
            side = 1.0 if q["pivot"][0] > 0 else -1.0
            sway = (0.045 + 0.028 * math.sin(float(idle) * 1.6)) * (1.0 - min(1.0, abs(swing) * 1.5)) * (1.0 - punch)
            rot = rot @ rot_z(side * sway)
        return rot

    hand_arm = next((q for q in spec["parts"] if q.get("kind") == "limb" and str(q.get("id", "")).startswith("arm")
                     and q.get("enabled", True) and q["pivot"][0] > 0), None)

    for p in spec["parts"]:
        if not p.get("enabled", True):
            continue
        kind, half = p["kind"], p["half"]
        uv = UV_NAMES.get(p.get("uv_legacy") if legacy and p.get("uv_legacy") else p.get("uv"))
        ouv = UV_NAMES.get(p.get("overlay_uv")) if p.get("overlay_uv") else None
        if uv is None:
            continue
        if kind == "limb":
            is_arm = str(p.get("id", "")).startswith("arm")
            rot = limb_rotation(p)
            pivot = np.array(p["pivot"], dtype=float)
            if is_arm:
                pivot = run_pt(shift_pt(pivot))
                rot = Rr @ rot
            else:
                pivot = pivot + np.array([0.0, 0.0, leg_back])
            center = pivot + rot @ np.array([0.0, -half[1], 0.0])
            add(center, half, rot, uv)
            if not legacy and ouv is not None:
                add(center, p.get("overlay_half", half), rot, ouv)
        elif kind == "body":
            center = run_pt(crouch_pt(p["center"]))
            rot = Rr @ Rc
            add(center, half, rot, uv)
            if ouv is not None:
                add(center, p.get("overlay_half", half), rot, ouv)
        elif kind == "head":
            c = np.array(p["center"], dtype=float)
            neck = np.array([c[0], shoulder_y, c[2]])
            # Голова поворачивается вокруг шеи: сначала взгляд вверх/вниз (pitch>0 = вверх), затем поворот вбок
            rot = rot_y(-rel_head) @ rot_x(max(-1.2, min(1.2, float(pitch))))
            center = run_pt(shift_pt(neck)) + rot @ (c - neck)
            add(center, half, rot, uv)
            if ouv is not None:
                add(center, p.get("overlay_half", half), rot, ouv)
        elif kind == "item" and int(held_block) > 0:
            c = np.array(p["center"], dtype=float)
            rot = Rr @ rot_x(-swing * float(p.get("swing", 0.35)))
            center = run_pt(shift_pt(c))
            if hand_arm is not None:                             # предмет в руке двигается вместе с рукой
                arm_rot = Rr @ limb_rotation(hand_arm)
                pivot0 = np.array(hand_arm["pivot"], dtype=float)
                center = run_pt(shift_pt(pivot0)) + arm_rot @ (c - pivot0)
                rot = arm_rot
            add(center, half, rot, uv)
    if not pieces:
        return np.zeros((0, 5), dtype=np.float32)
    return np.vstack(pieces).astype(np.float32)



def _normalise_skin_image(image):
    image = image.convert("RGBA")
    legacy = image.size == (64, 32)
    if image.size not in ((64, 64), (64, 32)):
        raise ValueError("Ожидается Minecraft PNG-скин 64x64 или 64x32")
    if legacy:
        canvas = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        canvas.paste(image, (0, 0))
        image = canvas
    return image, legacy


def _decode_skin_texture(ctx, data, fallback_path):
    image = None
    if data:
        try:
            raw = base64.b64decode(data.encode("ascii"), validate=True)
            if len(raw) <= 16384:
                candidate = Image.open(io.BytesIO(raw))
                if candidate.size in ((64, 64), (64, 32)):
                    candidate.load()
                    image = candidate
        except Exception:
            image = None
    if image is None:
        image = Image.open(fallback_path)
    image, _legacy = _normalise_skin_image(image)
    pixels = np.asarray(image, dtype=np.uint8)[::-1].copy()
    tex = ctx.texture((64, 64), 4, pixels.tobytes(), alignment=1)
    if moderngl is not None:
        tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
    tex.repeat_x = tex.repeat_y = False
    return tex


def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], float)


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], float)


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], float)


def box(center, half, R, color):
    """Куб -> (36, 6): xyz + цвет с затенением по грани."""
    p = (TPL_P * np.asarray(half)) @ R.T + center
    n = TPL_N @ R.T
    shade = 0.72 + 0.28 * (n @ LIGHT)
    col = np.asarray(color, float)[None, :] * shade[:, None]
    return np.hstack([p, col]).astype(np.float32)


def player_colors(nick):
    h = int(hashlib.md5(nick.encode("utf-8")).hexdigest()[:6], 16) / 0xFFFFFF
    return dict(shirt=colorsys.hsv_to_rgb(h, 0.62, 0.86), pants=colorsys.hsv_to_rgb((h + 0.55) % 1.0, 0.45, 0.42))


def build_player(origin, yaw, pitch, swing, colors):
    """Модель игрока высотой 1.8. origin — точка у ног (уже относительно камеры). -> (8*36, 6)."""
    k = 0.9
    ry = rot_y(-yaw)                                       # перед модели смотрит туда же, куда игрок
    leg_h, body_h, head = 0.75 * k / 2, 0.75 * k / 2, 0.25 * k   # половины высот
    hip, shoulder = 2 * leg_h, 2 * leg_h + 2 * body_h
    parts = []

    def at(local):
        return origin + ry @ np.asarray(local, float)

    for x, sw in ((-0.1125 * k, swing), (0.1125 * k, -swing)):               # ноги
        r = rot_x(sw)
        parts.append(box(at(np.array([x, hip, 0.0]) + r @ np.array([0.0, -leg_h, 0.0])),
                         (0.1125 * k, leg_h, 0.1125 * k), ry @ r, colors["pants"]))
    parts.append(box(at([0.0, hip + body_h, 0.0]), (0.225 * k, body_h, 0.1125 * k), ry, colors["shirt"]))   # тело
    for x, sw in ((-0.3375 * k, -swing), (0.3375 * k, swing)):                           # руки
        r = rot_x(sw)
        parts.append(box(at(np.array([x, shoulder - 0.02, 0.0]) + r @ np.array([0.0, -body_h + 0.02, 0.0])),
                         (0.1125 * k, body_h, 0.1125 * k), ry @ r, colors["shirt"]))
    rh = ry @ rot_x(pitch)                                                                # голова
    neck = np.array([0.0, shoulder, 0.0])
    hc = at(neck + rot_x(pitch) @ np.array([0.0, head, 0.0]))
    parts.append(box(hc, (head, head, head), rh, SKIN))
    for ex in (-0.09, 0.09):                                                              # глаза
        parts.append(box(hc + rh @ np.array([ex, 0.03, -head - 0.002]), (0.04, 0.04, 0.006), rh, EYE))
    return np.vstack(parts)


class RemotePlayer:
    def __init__(self, pid, nick, pos, yaw=0.0, pitch=0.0, skin_data="", legacy_skin=False):
        self.id, self.nick = pid, nick
        self.skin_data = skin_data or ""
        self.skin_texture = None
        self.legacy_skin = bool(legacy_skin)
        self.pos = np.array(pos, float)
        self.target = self.pos.copy()
        self.yaw = self.t_yaw = float(yaw)
        self.pitch = self.t_pitch = float(pitch)
        self.phase, self.amp, self.swing = 0.0, 0.0, 0.0
        self.attack = None                    # прогресс взмаха 0..1 или None
        self.age = 0.0
        self.sneak = 0.0
        self.head_pitch = float(pitch)
        self.body_yaw = float(yaw)
        self.run = 0.0
        self.held_block = 0
        self.health = 20.0
        self.hit_flash = 0.0
        self.colors = player_colors(nick)

    def update(self, dt):
        if np.abs(self.target - self.pos).max() > 10.0:           # телепорт — без «пролёта»
            self.pos = self.target.copy()
        k = 1.0 - math.exp(-dt * 16.0)
        old = self.pos.copy()
        self.pos += (self.target - self.pos) * k
        d = (self.t_yaw - self.yaw + math.pi) % (2 * math.pi) - math.pi
        self.yaw += d * k
        self.pitch += (self.t_pitch - self.pitch) * k
        speed = math.hypot(self.pos[0] - old[0], self.pos[2] - old[2]) / max(dt, 1e-4)
        self.amp += (min(1.0, speed / 3.0) - self.amp) * min(1.0, dt * 10.0)
        self.phase += speed * dt * 2.4
        self.swing = math.sin(self.phase) * 1.15 * self.amp
        self.age += dt
        if self.attack is not None:
            self.attack += dt / 0.30
            if self.attack >= 1.0:
                self.attack = None
        self.head_pitch += (self.t_pitch - self.head_pitch) * min(1.0, dt * 14.0)
        self.body_yaw = update_body_yaw(self.body_yaw, self.yaw, speed > 0.4, dt)
        run_target = max(0.0, min(1.0, (speed - RUN_SPEED) / 1.0)) if self.sneak < 0.3 else 0.0
        self.run += (run_target - self.run) * min(1.0, dt * 8.0)


class RemotePlayers:
    def __init__(self, ctx=None):
        self.players: dict[int, RemotePlayer] = {}
        self.ctx = ctx
        self.fallback_skin_path = os.path.join(RES, "resources", "default_skin.png")
        if ctx is not None:
            self.prog = ctx.program(vertex_shader=VERT_SRC, fragment_shader=FRAG_SRC)
            self.vbo = ctx.buffer(reserve=MAX_PLAYERS * BOXES_PER_PLAYER * 36 * FLOATS * 4)
            self.vao = ctx.vertex_array(self.prog, [(self.vbo, "3f 3f", "in_pos", "in_col")])
            self.skin_prog = ctx.program(vertex_shader=SKIN_VS, fragment_shader=SKIN_FS)
            self.skin_prog["skin"].value = 0
            self.skin_vbo = ctx.buffer(reserve=MAX_PLAYERS * 20 * 36 * 5 * 4)
            self.skin_vao = ctx.vertex_array(self.skin_prog, [(self.skin_vbo, "3f 2f", "in_pos", "in_uv")])
            self.fallback_skin = _decode_skin_texture(ctx, "", self.fallback_skin_path)

    def clear(self):
        for player in self.players.values():
            if player.skin_texture is not None and player.skin_texture is not self.fallback_skin:
                player.skin_texture.release()
        self.players.clear()

    def add(self, pid, nick, pos, yaw=0.0, pitch=0.0, skin_data="", legacy_skin=False):
        player = RemotePlayer(pid, nick, pos, yaw, pitch, skin_data, legacy_skin)
        self.players[pid] = player
        return player

    def set_skin(self, pid, skin_data, legacy_skin=False):
        player = self.players.get(pid)
        if player is None:
            return
        player.skin_data = skin_data or ""
        player.legacy_skin = bool(legacy_skin)
        if player.skin_texture is not None and player.skin_texture is not self.fallback_skin:
            player.skin_texture.release()
        player.skin_texture = None

    def remove(self, pid):
        player = self.players.pop(pid, None)
        if player is not None and player.skin_texture is not None and player.skin_texture is not self.fallback_skin:
            player.skin_texture.release()

    def _texture_for(self, player):
        if player.skin_texture is None and player.skin_data and self.ctx is not None:
            try:
                player.skin_texture = _decode_skin_texture(self.ctx, player.skin_data, self.fallback_skin_path)
            except Exception:
                player.skin_data = ""
                return self.fallback_skin
        return player.skin_texture if player.skin_texture is not None else self.fallback_skin

    def set_state(self, pid, pos, yaw, pitch, sneak=None, held=None, swing=None):
        p = self.players.get(pid)
        if p is not None:
            p.target = np.array(pos, float)
            p.t_yaw, p.t_pitch = float(yaw), float(pitch)
            if sneak is not None:
                p.sneak = max(0.0, min(1.0, float(sneak)))
            if held is not None:
                p.held_block = max(0, int(held))
            if swing is not None and float(swing) >= 0.55 and p.attack is None:     # сеть шлёт силу взмаха — запускаем анимацию
                p.attack = 0.0

    def update(self, dt):
        for p in self.players.values():
            p.update(dt)

    def vertices(self, cam, forward=None, max_distance=96.0):
        if not self.players:
            return np.zeros((0, FLOATS), np.float32)
        direction = None
        if forward is not None:
            direction = np.asarray(forward, dtype=float)
            length = float(np.linalg.norm(direction))
            direction = direction / length if length > 1e-8 else None
        visible = []
        for player in list(self.players.values())[:MAX_PLAYERS]:
            delta = player.pos + np.array([0.0, 0.9, 0.0]) - cam
            distance = float(np.linalg.norm(delta))
            if distance > max_distance:
                continue
            if direction is not None and distance > 2.0 and float(np.dot(delta, direction)) / distance <= -0.12:
                continue
            visible.append(player)
        if not visible:
            return np.zeros((0, FLOATS), np.float32)
        return np.vstack([build_player(p.pos - cam, p.yaw, p.pitch, p.swing, p.colors) for p in visible])

    def _draw_skin_mesh(self, vertices, mvp_bytes, texture, daylight=1.0, fog=(0.55,0.65,0.75), fog_start=1000.0, fog_end=1001.0):
        if self.ctx is None or not len(vertices):
            return
        ctx = self.ctx
        ctx.enable_only(moderngl.DEPTH_TEST | moderngl.BLEND)
        ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA)
        self.skin_prog["mvp"].write(mvp_bytes)
        self.skin_prog["daylight"].value = float(daylight)
        self.skin_prog["fog_color"].value = tuple(float(c) for c in fog)
        self.skin_prog["fog_start"].value = float(fog_start)
        self.skin_prog["fog_end"].value = float(fog_end)
        texture.use(0)
        self.skin_vbo.write(np.ascontiguousarray(vertices, dtype=np.float32).tobytes())
        self.skin_vao.render(moderngl.TRIANGLES, vertices=len(vertices))

    def draw_entity(self, mvp_bytes, cam, pos, yaw, pitch=0.0, swing=0.0, sneak=0.0,
                    skin_texture=None, legacy_skin=False, attack=0.0, idle=0.0, held_block=0,
                    head_yaw=None, run=0.0):
        """Draw the local avatar with the selected Minecraft skin in third-person."""
        if self.ctx is None:
            return
        origin = np.asarray(pos, float) - cam
        v = build_skinned_player(origin, yaw, swing, sneak, legacy_skin, pitch, held_block, attack, idle,
                                 head_yaw=head_yaw, run=run)
        self._draw_skin_mesh(v, mvp_bytes, skin_texture or self.fallback_skin)

    def draw(self, mvp_bytes, cam, daylight, fog, fog_start, fog_end, forward=None,
             fov=75.0, aspect=16.0 / 9.0):
        if not self.players or self.ctx is None:
            return
        for player in list(self.players.values())[:MAX_PLAYERS]:
            delta = player.pos + np.array([0.0, 0.9, 0.0]) - cam
            distance = float(np.linalg.norm(delta))
            if distance > 96.0:
                continue
            if forward is not None and not in_view_frustum(delta, forward, aspect, fov,
                                                           horizontal_radius=0.48,
                                                           vertical_radius=0.95):
                continue
            vertices = build_skinned_player(player.pos - cam, player.body_yaw, player.swing,
                                            getattr(player, "sneak", 0.0), player.legacy_skin,
                                            player.head_pitch, player.held_block,
                                            player.attack or 0.0, player.age,
                                            head_yaw=player.yaw, run=player.run)
            self._draw_skin_mesh(vertices, mvp_bytes, self._texture_for(player),
                                 daylight, fog, fog_start, fog_end)

    def draw_preview(self, skin_texture, framebuffer_size, viewport, legacy_skin=False):
        """Render a rotating 3D skin preview inside a UI viewport."""
        if self.ctx is None or skin_texture is None:
            return
        fbw, fbh = framebuffer_size
        x, y, w, h = (int(v) for v in viewport)
        if w < 2 or h < 2:
            return
        ctx = self.ctx
        old_viewport = ctx.viewport
        try:
            # ModernGL has no moderngl.SCISSOR_TEST constant. Scissor testing is
            # enabled by assigning Context.scissor (supported since ModernGL 5.6).
            # Set the baseline enable flags first, then apply the preview clip.
            ctx.enable_only(moderngl.DEPTH_TEST | moderngl.BLEND)
            ctx.viewport = (x, y, w, h)
            ctx.scissor = (x, y, w, h)
            ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA)
            ctx.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
            aspect = w / max(1, h)
            f = 1.0 / math.tan(math.radians(32.0) / 2.0)
            near, far = 0.05, 20.0
            projection = np.zeros((4,4), dtype=np.float32)
            projection[0,0], projection[1,1] = f / max(0.1, aspect), f
            projection[2,2], projection[2,3] = (far + near) / (near - far), 2*far*near/(near-far)
            projection[3,2] = -1.0
            eye = np.array([2.8, 1.55, -3.2], dtype=float)
            target = np.array([0.0, 0.9, 0.0], dtype=float)
            forward = target - eye
            forward /= np.linalg.norm(forward)
            right = np.cross(forward, np.array([0.0,1.0,0.0]))
            right /= np.linalg.norm(right)
            up = np.cross(right, forward)
            view = np.eye(4, dtype=np.float32)
            view[:3,:3] = np.vstack((right, up, -forward))
            view[:3,3] = -view[:3,:3] @ eye
            mvp = (projection @ view).astype(np.float32)
            vertices = build_skinned_player(np.zeros(3), math.radians(18), 0.0, 0.0, legacy_skin)
            self._draw_skin_mesh(vertices, mvp.T.tobytes(), skin_texture)
        finally:
            ctx.viewport = old_viewport
            # Restore enable flags before restoring the old scissor box because
            # assigning Context.scissor also enables/disables scissor testing.
            ctx.enable_only(moderngl.BLEND)
            # Раньше здесь восстанавливался СТАРЫЙ scissor-бокс экрана (размер окна
            # на момент создания контекста) -> после смены разрешения/F11 картинка
            # обрезалась и появлялись чёрные полосы. Просто выключаем scissor.
            ctx.scissor = None

    def release(self):
        self.clear()
        for name in ("skin_vao", "skin_vbo", "skin_prog", "fallback_skin", "vao", "vbo", "prog"):
            obj = getattr(self, name, None)
            if obj is not None:
                try:
                    obj.release()
                except Exception:
                    pass

    def tags(self, cam, mvp, width, height, max_dist=80.0):
        """Экранные позиции ников: [(ник, x, y, расстояние)], координаты как у окна (начало внизу слева)."""
        out = []
        for p in self.players.values():
            rel = p.pos + np.array([0.0, 2.15, 0.0]) - cam
            c = mvp @ np.array([rel[0], rel[1], rel[2], 1.0])
            dist = float(np.linalg.norm(rel))
            if c[3] <= 0.05 or dist > max_dist:
                continue
            x, y = (c[0] / c[3] * 0.5 + 0.5) * width, (c[1] / c[3] * 0.5 + 0.5) * height
            if -80 <= x <= width + 80 and -40 <= y <= height + 40:
                out.append((p.nick, x, y, dist))
        return out
