
"""Acrylic UI: текстуры, кнопки, шрифт, панели и отрисовка."""
import os
import struct
import time

import moderngl
import numpy as np
import pyglet

from .blocks import ATLAS_GRID, IS_PLANT, TILE_LUT, TORCH, EMIT_LVL


UI_VS = """#version 330
uniform vec2 res;

in vec2 in_pos;
in vec2 in_uv;
in vec4 in_col;
in float in_tex;

out vec2 v_uv;
out vec4 v_col;
out float v_tex;

void main() {
    gl_Position = vec4(in_pos / res * 2.0 - 1.0, 0.0, 1.0);
    v_uv = in_uv;
    v_col = in_col;
    v_tex = in_tex;
}
"""

UI_FS = """#version 330

uniform sampler2D atlas;
uniform sampler2D slot_texture;

uniform sampler2D button_normal;
uniform sampler2D button_large;
uniform sampler2D button_small;
uniform sampler2D button_square;
uniform sampler2D user_atlas;

in vec2 v_uv;
in vec4 v_col;
in float v_tex;

out vec4 f_color;

void main() {
    vec4 c = v_col;

    if (v_tex > 0.5 && v_tex < 1.5) {
        c = texture(atlas, v_uv) * v_col;
    }
    else if (v_tex > 1.5 && v_tex < 2.5) {
        c = texture(slot_texture, v_uv) * v_col;
    }
    else if (v_tex > 2.5 && v_tex < 3.5) {
        c = texture(button_normal, v_uv) * v_col;
    }
    else if (v_tex > 3.5 && v_tex < 4.5) {
        c = texture(button_large, v_uv) * v_col;
    }
    else if (v_tex > 4.5 && v_tex < 5.5) {
        c = texture(button_small, v_uv) * v_col;
    }
    else if (v_tex > 5.5 && v_tex < 6.5) {
        c = texture(button_square, v_uv) * v_col;
    }
    else if (v_tex > 6.5 && v_tex < 7.5) {
        c = texture(user_atlas, v_uv) * v_col;
    }

    f_color = c;
}
"""


MAX_VERTS = 24000

# Древесная палитра Acrylic
WOOD_DARK = (42, 27, 19, 245)
WOOD_PANEL = (56, 37, 26, 245)
WOOD_PANEL_LIGHT = (76, 49, 33, 245)
WOOD_BORDER = (139, 96, 64, 255)
WOOD_BORDER_LIGHT = (196, 154, 108, 255)
WOOD_HOVER = (222, 190, 151, 255)

ACCENT = (196, 154, 108)


def _f(c):
    return (
        c[0] / 255.0,
        c[1] / 255.0,
        c[2] / 255.0,
        (c[3] if len(c) > 3 else 255) / 255.0
    )


def tile_uv(tile, x0=0, x1=16, y0=0, y1=16):
    r, c = divmod(int(tile), ATLAS_GRID)

    return (
        (c * 16 + x0) / (16 * ATLAS_GRID),
        1 - (r * 16 + y1) / (16 * ATLAS_GRID),
        (c * 16 + x1) / (16 * ATLAS_GRID),
        1 - (r * 16 + y0) / (16 * ATLAS_GRID)
    )


def _font_family(path):
    """Читает название семейства шрифта непосредственно из TTF."""
    try:
        with open(path, "rb") as f:
            data = f.read()

        num_tables = struct.unpack_from(">H", data, 4)[0]
        name_offset = None
        name_length = None

        for i in range(num_tables):
            pos = 12 + i * 16
            tag = data[pos:pos + 4]

            if tag == b"name":
                name_offset, name_length = struct.unpack_from(
                    ">II", data, pos + 8
                )
                break

        if name_offset is None:
            return None

        table = data[name_offset:name_offset + name_length]
        count = struct.unpack_from(">H", table, 2)[0]

        names = []

        for i in range(count):
            pos = 6 + i * 12

            platform, encoding, language, name_id, length, offset = (
                struct.unpack_from(">HHHHHH", table, pos)
            )

            if name_id not in (1, 16):
                continue

            storage_offset = struct.unpack_from(">H", table, 4)[0]

            raw = table[
                storage_offset + offset:
                storage_offset + offset + length
            ]

            try:
                if platform in (0, 3):
                    value = raw.decode("utf-16-be").strip("\x00")
                else:
                    value = raw.decode("latin-1").strip("\x00")

                if value:
                    names.append((name_id, value))

            except Exception:
                pass

        # Сначала предпочитаем типографическое имя семейства.
        for wanted in (16, 1):
            for name_id, value in names:
                if name_id == wanted:
                    return value

    except Exception as e:
        print(f"[UI] Не удалось прочитать имя font.ttf: {e}")

    return None


def make_label(s, size, color, ax, ay, bold, width, font_name=None):
    kw = dict(multiline=True, width=width) if width else {}

    try:
        return pyglet.text.Label(
            s,
            font_name=font_name,
            font_size=size,
            weight="bold" if bold else "normal",
            color=color,
            anchor_x=ax,
            anchor_y=ay,
            **kw
        )
    except TypeError:
        return pyglet.text.Label(
            s,
            font_name=font_name,
            font_size=size,
            bold=bold,
            color=color,
            anchor_x=ax,
            anchor_y=ay,
            **kw
        )


class UI:
    def __init__(self, ctx, atlas_tex):
        self.ctx = ctx
        self.atlas = atlas_tex

        self.prog = ctx.program(
            vertex_shader=UI_VS,
            fragment_shader=UI_FS
        )

        self.prog["atlas"].value = 0
        self.prog["slot_texture"].value = 1

        self.prog["button_normal"].value = 2
        self.prog["button_large"].value = 3
        self.prog["button_small"].value = 4
        self.prog["button_square"].value = 5
        self.prog["user_atlas"].value = 6
        self.user_atlas = None

        self.vbo = ctx.buffer(reserve=MAX_VERTS * 9 * 4)

        self.vao = ctx.vertex_array(
            self.prog,
            [
                (
                    self.vbo,
                    "2f 2f 4f 1f",
                    "in_pos",
                    "in_uv",
                    "in_col",
                    "in_tex"
                )
            ]
        )

        self.slot_texture = None
        self.button_textures = {}

        self.slot_size = (0, 0)
        self.font_name = None

        self._load_slot_texture()
        self._load_button_textures()
        self._load_font()

        self.v = []
        self.texts = []
        self.areas = []
        self.labels = {}

        try:                                # прогрев: шейдеры pyglet для текста создаются заранее, в безопасный момент
            make_label(" ", 10, (255, 255, 255, 255), "left", "baseline", False, None, self.font_name)
        except Exception as exc:
            print(f"[UI] Прогрев текста не удался: {exc}")

        self.sc = 1.0
        self.fbw = 1
        self.fbh = 1
        self.mouse = (0, 0)

    # --------------------------------------------------
    # Поиск ресурсов
    # --------------------------------------------------

    def _resource_candidates(self, folder, filename):
        base = os.path.dirname(os.path.abspath(__file__))
        root = os.path.dirname(base)

        from .config import asset_dirs
        return [
            *[os.path.join(d, filename) for d in asset_dirs(folder)],      # рядом с exe → вшитые в exe
            os.path.join(base, folder, filename),
            os.path.join(root, folder, filename),
            os.path.join(os.getcwd(), folder, filename),
            os.path.join(os.getcwd(), "voxel", folder, filename)
        ]

    def _load_texture(self, path):
        img = pyglet.image.load(path)
        image_data = img.get_image_data()

        raw = image_data.get_data("RGBA", img.width * 4)

        tex = self.ctx.texture(
            (img.width, img.height),
            4,
            raw
        )

        tex.filter = (
            moderngl.NEAREST,
            moderngl.NEAREST
        )

        tex.repeat_x = False
        tex.repeat_y = False

        return tex, (img.width, img.height)

    def _load_slot_texture(self):
        for path in self._resource_candidates("textures", "slot.png"):
            if not os.path.isfile(path):
                continue

            try:
                self.slot_texture, self.slot_size = self._load_texture(path)

                print(
                    f"[UI] slot.png загружен: "
                    f"{self.slot_size[0]}x{self.slot_size[1]}"
                )
                return

            except Exception as e:
                print(f"[UI] Ошибка загрузки slot.png: {e}")

        print("[UI] slot.png не найден, используется запасной слот")

    def _load_button_textures(self):
        files = {
            "normal": "button.png",
            "large": "button_large.png",
            "small": "button_small.png",
            "square": "button_square.png"
        }

        for key, filename in files.items():
            loaded = False

            for path in self._resource_candidates("textures", filename):
                if not os.path.isfile(path):
                    continue

                try:
                    tex, size = self._load_texture(path)
                    self.button_textures[key] = tex

                    print(
                        f"[UI] {filename} загружен: "
                        f"{size[0]}x{size[1]}"
                    )

                    loaded = True
                    break

                except Exception as e:
                    print(f"[UI] Ошибка загрузки {filename}: {e}")

            if not loaded:
                print(f"[UI] {filename} не найден, будет запасной фон")

    def _load_font(self):
        for path in self._resource_candidates("resource", "font.ttf"):
            if not os.path.isfile(path):
                continue

            try:
                pyglet.font.add_file(path)

                family = _font_family(path)

                if family:
                    self.font_name = family
                    print(f"[UI] font.ttf подключён: {family}")
                else:
                    self.font_name = None
                    print("[UI] font.ttf добавлен, имя семейства не найдено")

                return

            except Exception as e:
                print(f"[UI] Ошибка подключения font.ttf: {e}")

        self.font_name = None
        print("[UI] resource/font.ttf не найден, используется системный шрифт")

    # --------------------------------------------------
    # Начало кадра
    # --------------------------------------------------

    def begin(self, fbw, fbh, sc):
        self.fbw = fbw
        self.fbh = fbh
        self.sc = sc

        self.v = []
        self.texts = []
        self.areas = []

    # --------------------------------------------------
    # Геометрия
    # --------------------------------------------------

    def _tri(self, pts, uvs, cols, tex):
        sc = self.sc

        for i in (0, 1, 2, 0, 2, 3):
            self.v.extend((
                pts[i][0] * sc,
                pts[i][1] * sc,
                uvs[i][0],
                uvs[i][1],
                *cols[i],
                tex
            ))

    def rect(self, x, y, w, h, c0, c1=None):
        a = _f(c0)
        b = _f(c1 if c1 else c0)

        self._tri(
            [
                (x, y),
                (x + w, y),
                (x + w, y + h),
                (x, y + h)
            ],
            [(0, 0)] * 4,
            [a, a, b, b],
            0.0
        )

    def border(self, x, y, w, h, t, col):
        self.rect(x, y, w, t, col)
        self.rect(x, y + h - t, w, t, col)
        self.rect(x, y + t, t, h - 2 * t, col)
        self.rect(x + w - t, y + t, t, h - 2 * t, col)

    def tex_poly(self, pts, uv, col=(255, 255, 255, 255)):
        u0, v0, u1, v1 = uv
        c = _f(col)

        self._tri(
            pts,
            [
                (u0, v1),
                (u1, v1),
                (u1, v0),
                (u0, v0)
            ],
            [c] * 4,
            1.0
        )

    def _textured_quad(
        self,
        x, y, w, h,
        texture_id,
        color=(255, 255, 255, 255)
    ):
        c = _f(color)

        self._tri(
            [
                (x, y),
                (x + w, y),
                (x + w, y + h),
                (x, y + h)
            ],
            [
                (0, 0),
                (1, 0),
                (1, 1),
                (0, 1)
            ],
            [c] * 4,
            texture_id
        )

    # --------------------------------------------------
    # Свои картинки (атлас из layouts/ui.json: виджет image)
    # --------------------------------------------------

    def set_user_atlas(self, image):
        """Загружает PIL-картинку (RGBA, строки сверху вниз) как атлас пользовательских картинок."""
        old = self.user_atlas
        self.user_atlas = None
        if image is not None:
            data = np.asarray(image.convert("RGBA"), dtype=np.uint8)[::-1].copy()
            tex = self.ctx.texture(image.size, 4, data.tobytes(), alignment=1)
            tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            tex.repeat_x = False
            tex.repeat_y = False
            self.user_atlas = tex
        if old is not None:
            try:
                old.release()
            except Exception:
                pass

    def user_quad(self, x, y, w, h, uv, color=(255, 255, 255, 255)):
        """Рисует прямоугольник из атласа: uv = (u0, v_низ, u1, v_верх)."""
        u0, vb, u1, vt = uv
        c = _f(color)
        self._tri(
            [(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
            [(u0, vb), (u1, vb), (u1, vt), (u0, vt)],
            [c] * 4,
            7.0
        )

    # --------------------------------------------------
    # Слоты
    # --------------------------------------------------

    def slot_image(self, x, y, size, alpha=255):
        if self.slot_texture is None:
            self.rect(
                x, y, size, size,
                (64, 43, 29, alpha),
                (35, 24, 18, alpha)
            )

            self.border(
                x, y, size, size,
                2,
                (139, 96, 64, alpha)
            )
            return

        self._textured_quad(
            x, y, size, size,
            2.0,
            (255, 255, 255, alpha)
        )

    # --------------------------------------------------
    # Иконки блоков
    # --------------------------------------------------

    def icon(self, block, cx, cy, size, alpha=255):
        if block == TORCH or IS_PLANT[block]:
            crop = (5, 11, 4, 16) if block == TORCH else (0, 16, 0, 16)
            w = size * 0.55 if block == TORCH else size

            self.tex_poly(
                [
                    (cx - w / 2, cy + size / 2),
                    (cx + w / 2, cy + size / 2),
                    (cx + w / 2, cy - size / 2),
                    (cx - w / 2, cy - size / 2)
                ],
                tile_uv(TILE_LUT[block, 0], *crop),
                (255, 255, 255, alpha)
            )
            return

        w = size * 0.5 * 0.87
        S = size

        T = (cx, cy + S * 0.5)
        RT = (cx + w, cy + S * 0.25)
        LT = (cx - w, cy + S * 0.25)
        C = (cx, cy)
        RB = (cx + w, cy - S * 0.25)
        LB = (cx - w, cy - S * 0.25)
        B = (cx, cy - S * 0.5)

        side = tile_uv(TILE_LUT[block, 0])
        top = tile_uv(TILE_LUT[block, 2])

        bright = EMIT_LVL[block] > 0

        sh = (
            (1.0, 0.86, 0.72)
            if bright
            else (1.0, 0.72, 0.52)
        )

        def col(m):
            return (
                int(255 * m),
                int(255 * m),
                int(255 * m),
                alpha
            )

        self.tex_poly([T, RT, C, LT], top, col(sh[0]))
        self.tex_poly([LT, C, B, LB], side, col(sh[1]))
        self.tex_poly([C, RT, RB, B], side, col(sh[2]))

    # --------------------------------------------------
    # Кнопки
    # --------------------------------------------------

    def _button_texture_type(self, w, h):
        ratio = w / max(1, h)

        if 0.78 <= ratio <= 1.25:
            return "square"

        if h <= 32 * self.sc or w <= 145 * self.sc:
            return "small"

        if h >= 60 * self.sc or w >= 400 * self.sc:
            return "large"

        return "normal"

    def button(
        self,
        ident,
        x,
        y,
        w,
        h,
        label,
        size=12,
        enabled=True,
        accent=False,
        plain=False,
        bg=None,
        border=None,
        fg=None,
        border_w=2
    ):
        mx, my = self.mouse

        hov = (
            enabled
            and x <= mx <= x + w
            and y <= my <= y + h
        )

        if not enabled:
            fg = (165, 145, 125, 170)
            tint = (170, 150, 130, 170)

        elif hov:
            fg = (38, 25, 17, 255)
            tint = (255, 239, 218, 255)

        else:
            fg = tuple(fg) if fg else (255, 245, 232, 255)
            tint = (255, 255, 255, 255)

        texture_type = self._button_texture_type(w, h)
        texture = None if plain else self.button_textures.get(texture_type)

        if texture is not None:
            texture_id = {
                "normal": 3.0,
                "large": 4.0,
                "small": 5.0,
                "square": 6.0
            }[texture_type]

            self._textured_quad(
                x, y, w, h,
                texture_id,
                tint
            )

        else:
            base = tuple(bg) if bg else (56, 37, 26, 255)

            if hov:
                bg = tuple(min(255, int(v + (255 - v) * 0.35)) for v in base[:3]) + (base[3],) if plain and bg else (196, 154, 108, 255)
            elif not enabled:
                bg = (48, 34, 25, 180)
            else:
                bg = base

            self.rect(x, y, w, h, bg)

            self.border(
                x, y, w, h,
                border_w,
                tuple(border) if border else (WOOD_BORDER_LIGHT if hov else WOOD_BORDER)
            )

        self.text(
            label,
            x + w / 2,
            y + h / 2,
            size,
            fg,
            "center",
            "center",
            bold=False
        )

        if enabled:
            self.areas.append((ident, x, y, w, h))

    # --------------------------------------------------
    # Поля ввода
    # --------------------------------------------------

    def field(
        self,
        ident,
        x,
        y,
        w,
        h,
        text,
        focused=False,
        placeholder="",
        bg=None,
        border=None,
        fg=None
    ):
        mx, my = self.mouse

        hov = (
            x <= mx <= x + w
            and y <= my <= y + h
        )

        self.rect(x, y, w, h, tuple(bg) if bg else (42, 28, 20, 245))

        border_color = (
            WOOD_BORDER_LIGHT
            if focused or hov
            else WOOD_BORDER
        )

        if border:
            border_color = tuple(border)

        self.border(x, y, w, h, 2, border_color)

        if text or focused:
            caret = (
                "|"
                if focused and int(time.time() * 2) % 2 == 0
                else ""
            )

            self.text(
                text + caret,
                x + 10,
                y + h / 2,
                11,
                tuple(fg) if fg else (255, 245, 232, 255),
                "left",
                "center"
            )

        else:
            self.text(
                placeholder,
                x + 10,
                y + h / 2,
                11,
                (174, 146, 121, 255),
                "left",
                "center"
            )

        self.areas.append((ident, x, y, w, h))

    # --------------------------------------------------
    # Текст
    # --------------------------------------------------

    def text(
        self,
        s,
        x,
        y,
        size=12,
        color=(255, 255, 255, 255),
        ax="left",
        ay="baseline",
        bold=False,
        shadow=False,
        width=None
    ):
        if not s:
            return

        if isinstance(s, bytes):
            s = s.decode("utf-8", errors="replace")

        s = str(s)

        if shadow:
            self.texts.append((
                s,
                x + 1,
                y - 1,
                size,
                (0, 0, 0, min(color[3], 190)),
                ax,
                ay,
                bold,
                width
            ))

        self.texts.append((
            s, x, y, size, tuple(color),
            ax, ay, bold, width
        ))

    def hit(self, x, y):
        for ident, ax, ay, w, h in reversed(self.areas):
            if ax <= x <= ax + w and ay <= y <= ay + h:
                return ident

        return None

    # --------------------------------------------------
    # Отрисовка
    # --------------------------------------------------

    def flush(self, reset=False):
        ctx = self.ctx

        if self.v:
            data = np.array(self.v, np.float32)

            n = min(len(data) // 9, MAX_VERTS)

            ctx.enable_only(moderngl.BLEND)

            ctx.blend_func = (
                moderngl.SRC_ALPHA,
                moderngl.ONE_MINUS_SRC_ALPHA
            )

            self.vbo.write(data[:n * 9].tobytes())

            self.atlas.use(0)

            if self.slot_texture is not None:
                self.slot_texture.use(1)

            if self.user_atlas is not None:
                self.user_atlas.use(6)

            for key, unit in (
                ("normal", 2),
                ("large", 3),
                ("small", 4),
                ("square", 5)
            ):
                tex = self.button_textures.get(key)

                if tex is not None:
                    tex.use(unit)

            self.prog["res"].value = (
                float(self.fbw),
                float(self.fbh)
            )

            self.vao.render(
                moderngl.TRIANGLES,
                vertices=n
            )

        ctx.enable_only(moderngl.NOTHING)

        if len(self.labels) > 500:
            self.labels.clear()

        for (
            s, x, y, size, color,
            ax, ay, bold, width
        ) in self.texts:

            key = (
                s, size, color,
                ax, ay, bold, width,
                self.font_name
            )

            lb = self.labels.get(key)

            try:
                if lb is None:
                    lb = make_label(
                        s,
                        size,
                        color,
                        ax,
                        ay,
                        bold,
                        width,
                        self.font_name
                    )

                    self.labels[key] = lb

                lb.x = x
                lb.y = y
                lb.draw()
            except Exception as exc:        # сбой GL при создании текста (напр. GLException 0x1282) не должен ронять игру
                if not getattr(self, "_label_warned", False):
                    self._label_warned = True
                    print(f"[UI] Текст не нарисован (кадр пропущен): {exc}")
                self.labels.pop(key, None)

        if reset:
            self.v.clear()
            self.texts.clear()
