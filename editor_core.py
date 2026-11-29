"""Ядро редактора Acrylic без Tkinter: документ (ui.json + models.json, отмена/повтор, сохранение) и рендер
превью интерфейса через Pillow (настоящая прозрачность, шрифт и текстуры игры)."""
import copy
import json
import math
import os
import sys
import time

from PIL import Image, ImageDraw, ImageFont, ImageEnhance

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from voxel import models as M                      # noqa: E402  (без pyglet)
from voxel import uidefaults as D                  # noqa: E402

UI_PATH = os.path.join(ROOT, "layouts", "ui.json")
MODELS_PATH = os.path.join(ROOT, "layouts", "models.json")
CMD_PATH = os.path.join(ROOT, "layouts", "_editor.json")
BG_PATHS = {"menu": os.path.join(ROOT, "layouts", "_bg_menu.png"), "world": os.path.join(ROOT, "layouts", "_bg_world.png")}
TEX = os.path.join(ROOT, "textures")
DW, DH = D.DW, D.DH
SKIN_FILE = {"normal": "button.png", "large": "button_large.png", "small": "button_small.png", "square": "button_square.png"}
FONT_PATHS = [os.path.join(ROOT, "resource", "font.ttf"), os.path.join(ROOT, "resources", "font.ttf")]
PT = 1.3333                                         # pyglet font_size в пунктах -> пиксели (96 dpi)

NEW = {
    "button": dict(w=320, h=48, text="Кнопка", size=12, action="", skin="auto"),
    "label": dict(w=200, h=24, text="Текст", size=14, align="center", color=[255, 245, 232, 255]),
    "panel": dict(w=300, h=200),
    "rect": dict(w=200, h=100, color=[0, 0, 0, 120]),
    "image": dict(w=300, h=170, src="", fit="stretch", color=[255, 255, 255, 255]),
    "field": dict(w=300, h=36, bind="mp.nick", hint="Введите текст"),
    "input": dict(w=500, h=30, bind="chat", size=11),
    "list": dict(w=500, h=240, source="worlds", row_h=54, gap=6, size=10, empty_text="Пусто"),
    "grid": dict(w=400, h=130, source="bag", cell=40, gap=5, cols=9),
    "hotbar": dict(w=498, h=50),
    "health": dict(w=178, h=9),
    "crosshair": dict(w=18, h=18),
    "progress": dict(w=200, h=8, bind="mining"),
    "log": dict(w=500, h=120, source="console", rows=6),
    "itemname": dict(w=300, h=40),
    "hudlines": dict(w=400, h=100, color=[255, 245, 232, 255]),
    "skinpreview": dict(w=230, h=300),
}

SAMPLES = {
    "nick": "Player", "rd": "5 чанков", "sens": "0.14", "fov": "80°", "volume": "100%", "particles": "вкл", "bob": "вкл",
    "skin": "default_skin.png", "version": "1.0", "fps": "144", "mp_error": "", "mp_hint": "", "lan_status": "поиск...",
    "conn_text": "Подключение к 127.0.0.1:25565", "conn_status": "Загрузка модов...", "world_error": "",
    "world_scroll_info": "1-5 из 7 · колесо мыши для прокрутки", "item_name": "Камень", "item_desc": "Прочный строительный блок",
    "inv_hint": "ЛКМ по ячейке сумки - обмен с выбранным слотом", "server_name": "Мой сервер", "ping": "12",
    "gamemode": "creative", "world_name": "Editor Preview",
}


def resolve(wd, W=DW, H=DH):
    """Та же формула, что в voxel/uilayout.py: (left, top, w, h) в опорных пикселях окна."""
    if wd.get("stretch"):
        return 0.0, 0.0, float(W), float(H)
    w, h = float(wd.get("w", 100)), float(wd.get("h", 40))
    a = wd.get("anchor", "c")
    v = 0 if a[0] == "t" else 1 if a[0] == "b" else .5
    k = 0 if a[-1] == "l" else 1 if a[-1] == "r" else .5
    return W * k + wd.get("x", 0) - w * k, H * v + wd.get("y", 0) - h * v, w, h


def anchor_k(anchor):
    v = 0 if anchor[0] == "t" else 1 if anchor[0] == "b" else .5
    k = 0 if anchor[-1] == "l" else 1 if anchor[-1] == "r" else .5
    return k, v


def wcolor(wd, key, default=None):
    v = wd.get(key)
    if not v:
        return default
    try:
        c = [int(x) for x in v]
        return tuple((c + [255] * 4)[:4])
    except (TypeError, ValueError):
        return default


def light(c, k=0.3):
    return tuple(min(255, int(v + (255 - v) * k)) for v in c[:3]) + (c[3] if len(c) > 3 else 255,)


def children_of(widgets, idx):
    """Индексы всех потомков виджета idx (по полю parent = id родителя), без самого родителя."""
    by_parent = {}
    for i, w in enumerate(widgets):
        p = w.get("parent")
        if p:
            by_parent.setdefault(p, []).append(i)
    out, stack, seen = [], [widgets[idx]["id"]], {widgets[idx]["id"]}
    while stack:
        pid = stack.pop()
        for i in by_parent.get(pid, ()):
            if widgets[i]["id"] in seen:
                continue
            seen.add(widgets[i]["id"])
            out.append(i)
            stack.append(widgets[i]["id"])
    return sorted(out)


def fmt(text, vals):
    if "{" not in text:
        return text
    try:
        return text.format_map(type("S", (dict,), {"__missing__": lambda s, k: ""})(vals))
    except Exception:
        return text


# ====================================================================== документ
class Doc:
    """ui.json + models.json в памяти, общий журнал отмены/повтора, атомарное сохранение."""

    def __init__(self):
        self.ui = self._load_ui()
        self.models = self._load_models()
        self.undo_st, self.redo_st = [], []
        self.dirty = False

    @staticmethod
    def _load_ui():
        try:
            with open(UI_PATH, "r", encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        d.setdefault("version", 2)
        d.setdefault("settings", {})
        sc = d.setdefault("scenes", {})
        for name in D.SCENES:
            s = sc.get(name)
            if not s or (not s.get("widgets") and not s.get("replace")):
                sc[name] = D.default_scene(name)
        return d

    @staticmethod
    def _load_models():
        try:
            with open(MODELS_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, ValueError):
            raw = {}
        base = M.default_models()
        if isinstance(raw.get("player"), dict):
            base["player"] = M._clean_player(raw["player"])
        if isinstance(raw.get("hand"), dict):
            base["hand"] = M._clean_hand(raw["hand"])
        return base

    def widgets(self, scene):
        return self.ui["scenes"][scene]["widgets"]

    def uid(self, scene, base):
        ids = {w["id"] for w in self.widgets(scene)}
        if base not in ids:
            return base
        i = 2
        while "%s_%d" % (base, i) in ids:
            i += 1
        return "%s_%d" % (base, i)

    # ---- история
    def snapshot(self):
        return json.dumps({"ui": self.ui, "models": self.models}, ensure_ascii=False)

    def push(self):
        self.undo_st.append(self.snapshot())
        del self.undo_st[:-100]
        self.redo_st.clear()

    def _restore(self, s):
        d = json.loads(s)
        self.ui, self.models = d["ui"], d["models"]

    def undo(self):
        if not self.undo_st:
            return False
        self.redo_st.append(self.snapshot())
        self._restore(self.undo_st.pop())
        return True

    def redo(self):
        if not self.redo_st:
            return False
        self.undo_st.append(self.snapshot())
        self._restore(self.redo_st.pop())
        return True

    # ---- запись
    @staticmethod
    def _write(path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)                        # атомарно: игра не прочитает половину файла

    def save(self):
        self._write(UI_PATH, self.ui)
        self._write(MODELS_PATH, self.models)
        self.dirty = False

    def reset_scene(self, scene):
        self.ui["scenes"][scene] = D.default_scene(scene)


def send_command(scene=None, capture=False):
    """Команда для игры в режиме предпросмотра: показать сцену / сделать снимок мира для фона."""
    d = {"seq": time.time_ns(), "scene": scene, "capture": bool(capture)}
    Doc._write(CMD_PATH, d)


# ====================================================================== рендер
class Renderer:
    def __init__(self):
        self._fonts, self._tex, self._bg, self._user = {}, {}, {}, {}
        self.font_path = next((p for p in FONT_PATHS if os.path.isfile(p)), None)

    # ---- ресурсы
    def font(self, px):
        px = max(5, int(round(px)))
        f = self._fonts.get(px)
        if f is None:
            try:
                f = ImageFont.truetype(self.font_path, px) if self.font_path else ImageFont.load_default()
            except OSError:
                f = ImageFont.load_default()
            self._fonts[px] = f
        return f

    def skin_name(self, wd, w, h):
        sk = wd.get("skin", "auto")
        if sk == "auto":
            r = w / max(1, h)
            sk = "square" if .78 <= r <= 1.25 else "small" if h <= 32 or w <= 145 else "large" if h >= 60 or w >= 400 else "normal"
        return sk

    def tex_image(self, name, w, h):
        path = os.path.join(TEX, name)
        try:
            key = (path, os.stat(path).st_mtime_ns, max(1, int(w)), max(1, int(h)))
        except OSError:
            return None
        im = self._tex.get(key)
        if im is None:
            if len(self._tex) > 300:
                self._tex.clear()
            try:
                im = Image.open(path).convert("RGBA").resize((key[2], key[3]), Image.NEAREST)
            except OSError:
                return None
            self._tex[key] = im
        return im

    @staticmethod
    def image_path(src):
        src = os.path.expanduser(str(src or ""))
        return src if os.path.isabs(src) else os.path.join(ROOT, src)

    def user_image(self, src):
        """Картинка виджета image (любой путь: относительно папки движка или абсолютный) или None."""
        if not src:
            return None
        path = self.image_path(src)
        try:
            mt = os.stat(path).st_mtime_ns
        except OSError:
            return None
        c = self._user.get(path)
        if c is None or c[0] != mt:
            try:
                im = Image.open(path).convert("RGBA")
                im.load()
            except Exception:
                return None
            if len(self._user) > 40:
                self._user.clear()
            c = self._user[path] = (mt, im)
        return c[1]

    def background(self, kind):
        """Снимок мира, сделанный игрой (layouts/_bg_*.png), или None."""
        path = BG_PATHS.get(kind)
        try:
            mt = os.stat(path).st_mtime_ns
        except (OSError, TypeError):
            return None
        c = self._bg.get(kind)
        if c is None or c[0] != mt:
            try:
                im = Image.open(path).convert("RGB")
                im.load()
            except OSError:
                return None
            c = self._bg[kind] = (mt, im)
        return c[1]

    # ---- основной рендер
    def render(self, widgets, size, z, ox, oy, bg=None, opts=None, grid=False):
        opts = opts or {}
        cw, ch = max(10, int(size[0])), max(10, int(size[1]))
        img = Image.new("RGB", (cw, ch), (24, 25, 28))
        dw, dh = int(DW * z), int(DH * z)
        if bg is not None:
            b = bg.resize((max(1, dw), max(1, dh)), Image.BILINEAR)
            if opts.get("dim"):
                b = ImageEnhance.Brightness(b).enhance(.8)
            img.paste(b, (int(ox), int(oy)))
        else:
            ImageDraw.Draw(img).rectangle([ox, oy, ox + dw, oy + dh], fill=(38, 41, 48))
        d = ImageDraw.Draw(img, "RGBA")
        if grid and z > .3:
            for gx in range(0, DW + 1, 40):
                d.line([ox + gx * z, oy, ox + gx * z, oy + dh], fill=(255, 255, 255, 14))
            for gy in range(0, DH + 1, 40):
                d.line([ox, oy + gy * z, ox + dw, oy + gy * z], fill=(255, 255, 255, 14))
        vals = dict(SAMPLES)
        if opts.get("errors"):
            vals["mp_error"] = vals["world_error"] = "Пример сообщения об ошибке"
        for wd in widgets:
            if not wd.get("visible", True):
                continue
            if not self.cond(wd, vals, opts):
                continue
            try:
                self.draw_widget(img, d, wd, z, ox, oy, vals, opts)
            except Exception:
                pass                                   # редактор не должен падать из-за странного значения
        d.rectangle([ox, oy, ox + dw, oy + dh], outline=(110, 112, 120, 255))
        return img

    @staticmethod
    def cond(wd, vals, opts):
        mode = wd.get("mode")
        if mode and mode != opts.get("mode", "creative"):
            return False
        si = wd.get("show_if")
        if si:
            neg = si.startswith("!")
            if bool(vals.get(si.lstrip("!"), "")) == neg:
                return False
        return True

    # ---- примитивы
    @staticmethod
    def _box(wd, z, ox, oy):
        l, t, w, h = resolve(wd)
        return ox + l * z, oy + t * z, ox + (l + w) * z, oy + (t + h) * z

    def text(self, d, s, x, y, size, col, align="center", bold=False, shadow=True, anchor_v="m", z=1.0):
        if not s:
            return
        f = self.font(size * PT * z)
        a = {"left": "l", "right": "r", "center": "m"}.get(align, "m") + anchor_v
        sw = 1 if bold and size * z >= 14 else 0
        if shadow:
            d.text((x + 1, y + 1), s, font=f, fill=(0, 0, 0, min(190, col[3] if len(col) > 3 else 255)), anchor=a, stroke_width=sw)
        d.text((x, y), s, font=f, fill=tuple(col) if len(col) == 4 else tuple(col) + (255,), anchor=a, stroke_width=sw)

    @staticmethod
    def _col(c, default=(255, 245, 232, 255)):
        try:
            c = [int(v) for v in c]
            return tuple((c + [255] * 4)[:4])
        except (TypeError, ValueError):
            return default

    def _panel(self, d, x0, y0, x1, y1, z):
        d.rectangle([x0 - 4 * z, y0 - 4 * z, x1 + 4 * z, y1 + 4 * z], fill=(0, 0, 0, 155))
        d.rectangle([x0, y0, x1, y1], fill=(42, 27, 19, 245), outline=(139, 96, 64, 255), width=max(1, int(2 * z)))
        d.rectangle([x0 + 4 * z, y0 + 4 * z, x1 - 4 * z, y1 - 4 * z], outline=(105, 72, 49, 190))

    def _slot(self, img, d, x0, y0, s, z, selected=False, block=False, count=0):
        d.rectangle([x0, y0, x0 + s, y0 + s], fill=(20, 16, 14, 255), outline=(196, 154, 108, 255) if selected else (139, 96, 64, 255),
                    width=max(1, int(2 * z)))
        d.rectangle([x0 + 2 * z, y0 + 2 * z, x0 + s - 2 * z, y0 + s - 2 * z], fill=(53, 37, 27, 255))
        if selected:
            d.rectangle([x0 - 2 * z, y0 - 2 * z, x0 + s + 2 * z, y0 + s + 2 * z], outline=(236, 196, 133, 255), width=max(1, int(2 * z)))
        if block:
            m = s * .22
            d.rectangle([x0 + m, y0 + m, x0 + s - m, y0 + s - m], fill=(112, 160, 88, 255), outline=(30, 20, 14, 255))
        if count > 1:
            self.text(d, str(count), x0 + s - 3 * z, y0 + s - 3 * z, 8, (255, 250, 239, 255), "right", anchor_v="b", z=z)

    # ---- виджеты
    def draw_widget(self, img, d, wd, z, ox, oy, vals, opts):
        t = wd.get("type", "label")
        x0, y0, x1, y1 = self._box(wd, z, ox, oy)
        w, h = x1 - x0, y1 - y0
        col = self._col(wd.get("color", (255, 245, 232, 255)))
        size = float(wd.get("size", 12))
        text = fmt(str(wd.get("text", "")), vals)
        lw = max(1, int(2 * z))
        if t == "panel":
            bg, br = wcolor(wd, "bg"), wcolor(wd, "border")
            if bg is None and br is None and wd.get("skin") != "none":
                self._panel(d, x0, y0, x1, y1, z)
            else:
                d.rectangle([x0, y0, x1, y1], fill=bg if bg is not None else (42, 27, 19, 245))
                bw = int(float(wd.get("border_w", 2)) * z)
                if bw > 0 and (br is not None or bg is None):
                    d.rectangle([x0, y0, x1, y1], outline=br if br is not None else (139, 96, 64, 255), width=bw)
        elif t == "image":
            self._image(img, d, wd, x0, y0, x1, y1)
        elif t == "rect":
            c2 = wd.get("color2")
            if c2:
                bot, top = col, self._col(c2)
                n = max(1, int(h))
                for i in range(n):                          # color — внизу, color2 — вверху (как в ui.rect)
                    k = i / max(1, n - 1)
                    c = tuple(int(top[j] + (bot[j] - top[j]) * k) for j in range(4))
                    d.line([x0, y0 + i, x1, y0 + i], fill=c)
            else:
                d.rectangle([x0, y0, x1, y1], fill=col)
        elif t == "label":
            al = wd.get("align") or "center"
            tx = x0 if al == "left" else x1 if al == "right" else (x0 + x1) / 2
            self.text(d, text, tx, (y0 + y1) / 2, size, col, al, bool(wd.get("bold")), z=z)
        elif t == "button":
            self._button(img, d, wd, x0, y0, x1, y1, z, text, col, size, vals)
        elif t == "field":
            d.rectangle([x0, y0, x1, y1], fill=wcolor(wd, "bg", (42, 28, 20, 245)), outline=wcolor(wd, "border", (139, 96, 64, 255)), width=lw)
            val = {"mp.nick": "Player", "mp.ip": "127.0.0.1", "mp.port": "25565", "cfg.nick": "Player",
                   "world.name": "Новый мир", "world.seed": ""}.get(wd.get("bind", ""), "")
            if val:
                self.text(d, val, x0 + 10 * z, (y0 + y1) / 2, 11, col, "left", shadow=False, z=z)
            else:
                self.text(d, wd.get("hint", ""), x0 + 10 * z, (y0 + y1) / 2, 11, (174, 146, 121, 255), "left", shadow=False, z=z)
        elif t == "input":
            console = wd.get("bind") == "console"
            d.rectangle([x0, y0, x1, y1], fill=wcolor(wd, "bg", (42, 27, 19, 255) if console else (22, 18, 16, 255)),
                        outline=wcolor(wd, "border", (139, 96, 64, 255) if console else (196, 154, 108, 255)))
            self.text(d, "> help" if console else "Привет, мир!", x0 + 9 * z, (y0 + y1) / 2, float(wd.get("size", 11)),
                      col, "left", shadow=False, z=z)
        elif t == "list":
            self._list(img, d, wd, x0, y0, x1, y1, z, size)
        elif t == "grid":
            self._grid(img, d, wd, x0, y0, x1, y1, z, opts)
        elif t == "hotbar":
            s = h
            gap = max(0.0, (w - 9 * s) / 8)
            for i in range(9):
                self._slot(img, d, x0 + i * (s + gap), y0, s, z, i == 0, block=i < 5, count=64 if i < 5 else 0)
        elif t == "health":
            n = 20
            cell = w / (n + (n - 1) * 2 / 7)
            gap = cell * 2 / 7
            full = wcolor(wd, "color") if wd.get("color") and list(wd.get("color")) != [255, 245, 232, 255] else (196, 48, 61, 255)
            d.rectangle([x0 - 4 * h / 9, y0 - 3 * h / 9, x1 + 4 * h / 9, y1 + 3 * h / 9], fill=wcolor(wd, "bg", (16, 13, 18, 225)), outline=(102, 67, 56, 255))
            for i in range(n):
                cx = x0 + i * (cell + gap)
                d.rectangle([cx, y0, cx + cell, y1], fill=(58, 31, 37, 255))
                if i < 15:
                    d.rectangle([cx + 1, y0 + 1, cx + cell - 1, y1 - 1], fill=full)
        elif t == "crosshair":
            cx, cy, k = (x0 + x1) / 2, (y0 + y1) / 2, w / 18.0
            for dx, dy, aw, ah in ((-9, -1, 6, 2), (3, -1, 6, 2), (-1, 3, 2, 6), (-1, -9, 2, 6)):
                d.rectangle([cx + dx * k, cy + dy * k, cx + (dx + aw) * k, cy + (dy + ah) * k], fill=col, outline=(0, 0, 0, 180))
        elif t == "progress":
            d.rectangle([x0, y0, x1, y1], fill=wcolor(wd, "bg", (42, 27, 19, 255)), outline=wcolor(wd, "border", (139, 96, 64, 255)))
            d.rectangle([x0, y0, x0 + w * .6, y1], fill=wcolor(wd, "color", (215, 151, 73, 255) if wd.get("bind") != "mods" else (196, 154, 108, 255)))
        elif t == "itemname":
            self.text(d, "Камень", (x0 + x1) / 2, y0 + h * .32, 13, (255, 245, 232, 255), bold=True, z=z)
            self.text(d, "свет 14", (x0 + x1) / 2, y0 + h * .8, 10, (255, 214, 120, 255), z=z)
        elif t == "hudlines":
            for i, line in enumerate(("Равнины · Лето · Ясно · день 1", "сервер «Мой сервер» · игроков 2 · пинг 12 мс")):
                self.text(d, line, x0, y0 + 10 * z + i * 16 * z, 10, col, "left", z=z)
        elif t == "log":
            self._log(d, wd, x0, y0, x1, y1, z, col)
        elif t == "skinpreview":
            d.rectangle([x0, y0, x1, y1], outline=(160, 130, 100, 160))
            cx = (x0 + x1) / 2
            d.rectangle([cx - w * .12, y0 + h * .08, cx + w * .12, y0 + h * .27], fill=(190, 150, 120, 255))
            d.rectangle([cx - w * .17, y0 + h * .27, cx + w * .17, y0 + h * .6], fill=(60, 120, 180, 255))
            d.rectangle([cx - w * .17, y0 + h * .6, cx - .01 * w, y0 + h * .92], fill=(50, 50, 120, 255))
            d.rectangle([cx + .01 * w, y0 + h * .6, cx + w * .17, y0 + h * .92], fill=(50, 50, 120, 255))
            self.text(d, "3D-персонаж", cx, y1 - 8 * z, 7, (200, 200, 200, 200), z=z)

    def _image(self, img, d, wd, x0, y0, x1, y1):
        w, h = max(1, int(x1 - x0)), max(1, int(y1 - y0))
        im = self.user_image(wd.get("src"))
        if im is None:                                   # файла нет — показываем рамку-заглушку
            d.rectangle([x0, y0, x1, y1], fill=(60, 60, 70, 120), outline=(150, 150, 170, 200))
            d.line([x0, y0, x1, y1], fill=(150, 150, 170, 120))
            d.line([x0, y1, x1, y0], fill=(150, 150, 170, 120))
            self.text(d, wd.get("src") or "(нет картинки)", (x0 + x1) / 2, (y0 + y1) / 2, 8, (200, 200, 210, 220), shadow=False)
            return
        fit = wd.get("fit", "stretch")
        iw, ih = im.size
        if fit == "contain":
            k = min(w / iw, h / ih)
            nw, nh = max(1, int(iw * k)), max(1, int(ih * k))
            pic, px, py = im.resize((nw, nh), Image.BILINEAR), int(x0 + (w - nw) / 2), int(y0 + (h - nh) / 2)
        elif fit == "cover":
            k = max(w / iw, h / ih)
            pic = im.resize((max(1, int(iw * k)), max(1, int(ih * k))), Image.BILINEAR)
            cx, cy = (pic.width - w) // 2, (pic.height - h) // 2
            pic, px, py = pic.crop((cx, cy, cx + w, cy + h)), int(x0), int(y0)
        else:
            pic, px, py = im.resize((w, h), Image.BILINEAR), int(x0), int(y0)
        tint = wcolor(wd, "color", (255, 255, 255, 255))
        if tint != (255, 255, 255, 255):
            r, g, b, a = pic.split()
            mul = lambda ch, k: ch.point(lambda v: v * k // 255)
            pic = Image.merge("RGBA", (mul(r, tint[0]), mul(g, tint[1]), mul(b, tint[2]), mul(a, tint[3])))
        img.paste(pic, (px, py), pic)

    def _button(self, img, d, wd, x0, y0, x1, y1, z, text, col, size, vals):
        w, h = x1 - x0, y1 - y0
        sk = self.skin_name(wd, w / z, h / z)
        plain = wd.get("skin") == "none"
        tex = None if plain else self.tex_image(SKIN_FILE.get(sk, "button.png"), w, h)
        if tex is not None:
            img.paste(tex, (int(x0), int(y0)), tex)
        else:
            d.rectangle([x0, y0, x1, y1], fill=wcolor(wd, "bg", (56, 37, 26, 255)),
                        outline=wcolor(wd, "border", (139, 96, 64, 255)), width=int(float(wd.get("border_w", 2)) * z))
        a = wd.get("active")
        if a and "=" in a:
            k, v = a.split("=", 1)
            if k.strip() == "world_type" and v.strip() == "flat":    # пример: активная кнопка подсвечена
                d.rectangle([x0 - 2, y0 - 2, x1 + 2, y1 + 2], outline=(196, 154, 108, 255), width=max(1, int(3 * z)))
        self.text(d, text, (x0 + x1) / 2, (y0 + y1) / 2, size, col, shadow=False, z=z)

    def _list(self, img, d, wd, x0, y0, x1, y1, z, size):
        rh, gp = float(wd.get("row_h", 54)) * z, float(wd.get("gap", 6)) * z
        w, h = x1 - x0, y1 - y0
        servers = wd.get("source") == "servers"
        if servers or wd.get("box") or wd.get("bg"):
            d.rectangle([x0, y0, x1, y1], fill=wcolor(wd, "bg", (42, 27, 19, 245)), outline=wcolor(wd, "border", (139, 96, 64, 255)),
                        width=max(1, int(2 * z)))
        row_bg, row_br = wcolor(wd, "row_bg"), wcolor(wd, "row_border")
        tcol = self._col(wd.get("color", (255, 245, 232, 255)))
        pad = 6 * z if servers else 0
        n = max(1, int((h - 2 * pad + gp) // (rh + gp)))
        shown = min(n, 2 if servers else 3)
        for i in range(shown):
            ry = y0 + pad + i * (rh + gp)
            rx0, rx1 = x0 + pad, x1 - pad
            if servers:
                d.rectangle([rx0, ry, rx1, ry + rh], fill=(light(row_bg, .3) if i == 0 else row_bg) if row_bg else (76, 49, 33, 220) if i == 0 else (42, 27, 19, 220),
                            outline=row_br or (139, 96, 64, 255))
                d.rectangle([rx0 + 12 * z, ry + 10 * z, rx0 + 20 * z, ry + 18 * z], fill=(100, 220, 125, 255))
                self.text(d, "Мой сервер", rx0 + 30 * z, ry + 14 * z, size, (255, 245, 232, 255), "left", True, z=z)
                self.text(d, "Добро пожаловать!", rx0 + 30 * z, ry + rh - 13 * z, size * .85, (218, 190, 160, 255), "left", z=z)
                self.text(d, "1/8", rx1 - 14 * z, ry + 14 * z, size, (255, 245, 232, 255), "right", z=z)
            else:
                if wd.get("row_skin") == "none":                 # строка без текстуры кнопки
                    d.rectangle([x0, ry, x1, ry + rh], fill=row_bg or (56, 37, 26, 255), outline=row_br or (139, 96, 64, 255),
                                width=max(1, int(2 * z)))
                else:
                    tex = self.tex_image("button_large.png" if rh / z >= 60 else "button.png", x1 - x0, rh)
                    if tex is not None:
                        img.paste(tex, (int(x0), int(ry)), tex)
                    else:
                        d.rectangle([x0, ry, x1, ry + rh], fill=(56, 37, 26, 255), outline=(139, 96, 64, 255), width=max(1, int(2 * z)))
                self.text(d, "Мой мир   ·   Плоский   ·   seed 1", (x0 + x1) / 2, ry + rh / 2, size, tcol, z=z, shadow=False)
        if shown < n:
            self.text(d, "… ещё %d строк (по высоте списка)" % (n - shown), x0 + 8 * z, y1 - 8 * z, 7, (160, 140, 120, 200), "left", z=z)

    def _grid(self, img, d, wd, x0, y0, x1, y1, z, opts):
        src = wd.get("source", "bag")
        cell, gap = float(wd.get("cell", 40)) * z, float(wd.get("gap", 5)) * z
        chh = float(wd.get("cell_h", wd.get("cell", 40))) * z
        cols = max(1, int(wd.get("cols", 9)))
        rows = max(1, int(((y1 - y0) + gap) // (chh + gap)))
        counts = {"tabs": 8, "creative": 33, "bag": 27, "hotbar_slots": 9, "recipes": 4}
        for i in range(counts.get(src, 9)):
            r, c = divmod(i, cols)
            if r >= rows:
                break
            cx, cy = x0 + c * (cell + gap), y0 + r * (chh + gap)
            if src == "recipes":
                d.rectangle([cx, cy, cx + cell, cy + chh], fill=(43, 31, 24, 255), outline=(139, 96, 64, 255), width=max(1, int(2 * z)))
                self.text(d, ("Доски", "Кирпич", "Дверь", "Кровать")[i], cx + 40 * z, cy + chh / 2, 9, (255, 241, 220, 255), "left", z=z)
            elif src == "tabs":
                d.rectangle([cx, cy, cx + cell, cy + chh], fill=(43, 31, 24, 255), outline=(196, 154, 108, 255) if i == 0 else (139, 96, 64, 255),
                            width=max(1, int(2 * z)))
            else:
                self._slot(img, d, cx, cy, cell, z, selected=(src == "hotbar_slots" and i == 0),
                           block=(src != "bag" or i < 4) and i % 3 != 2, count=64 if src in ("creative", "hotbar_slots") else 0)

    def _log(self, d, wd, x0, y0, x1, y1, z, col):
        src = wd.get("source", "console")
        rh = (20.0 if src == "chat" else 17.0) * z
        rows = max(1, int((y1 - y0) // rh))
        sample = {"chat": [("Steve", "Привет! Это тестовый чат."), ("Alex", "Строим дом у реки?"), ("Steve", "Да, я возьму доски.")],
                  "console": [("12:00:01", "Acrylic запущен · GPU: Example"), ("12:00:02", "Esc — пауза · E — инвентарь"),
                              ("12:00:05", "Это тестовое предупреждение"), ("12:00:06", "Это тестовая ошибка")],
                  "recent": [("", "Создан мир «Editor Preview»"), ("", "Игра сохранена")]}[src if src in ("chat", "console") else "recent"]
        lines = sample[-rows:]
        for i, item in enumerate(reversed(lines)):
            yy = y1 - rh / 2 - i * rh
            if src == "chat":
                self.text(d, item[0] + ":", x0, yy, 9, (225, 177, 119, 255), "left", True, z=z)
                self.text(d, item[1], x0 + 70 * z, yy, 9, (240, 235, 224, 255), "left", z=z)
            elif src == "console":
                self.text(d, item[0], x0 + 4 * z, yy, 9, (174, 146, 121, 255), "left", z=z, shadow=False)
                self.text(d, item[1], x0 + 68 * z, yy, 10, (255, 245, 232, 255), "left", z=z, shadow=False)
            else:
                self.text(d, item[1], x0, yy, 10, (255, 245, 232, 255), "left", z=z)


# ====================================================================== 3D-превью моделей
def model_boxes(spec, swing=0.0, crouch=0.0):
    """Список (id, [8 вершин]) кубоидов модели игрока в блоках (то же, что делает remote.build_skinned_player)."""
    scale, drop = float(spec["scale"]), float(spec["crouch_drop"])

    def rx(a, v):
        c, s = math.cos(a), math.sin(a)
        return (v[0], v[1] * c - v[2] * s, v[1] * s + v[2] * c)

    out = []
    for p in spec["parts"]:
        if not p.get("enabled", True):
            continue
        half = p["half"]
        rot, center = 0.0, None
        kind = p["kind"]
        if kind == "limb":
            rot = swing * float(p.get("swing", 0.0))
            off = rx(rot, (0.0, -half[1], 0.0))
            center = [p["pivot"][i] + off[i] for i in range(3)]
        elif kind == "body":
            h = half[1] * (1 - float(p.get("squash", .12)) * crouch)
            center = [p["center"][0], p["center"][1] - half[1] + h, p["center"][2]]
            half = (half[0], h, half[2])
        elif kind == "head" or kind == "item":
            center = [p["center"][0], p["center"][1] - drop * crouch, p["center"][2]]
        pts = []
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    v = rx(rot, (sx * half[0], sy * half[1], sz * half[2]))
                    pts.append(tuple((center[i] + v[i]) * scale for i in range(3)))
        pts = [(x, y + 0, z_) for x, y, z_ in pts]
        out.append((p["id"], [(x, y + (-drop * crouch) * scale, z_) for x, y, z_ in pts]))
    return out


BOX_EDGES = [(0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7)]
