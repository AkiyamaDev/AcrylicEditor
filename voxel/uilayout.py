"""Слой раскладок UI. Читает layouts/ui.json (его правит editor.py) и рисует виджеты
поверх встроенных экранов или вместо них. Файл и текстуры перечитываются «на лету».

Все экраны игры (меню, выбор мира, создание мира, сетевая игра, подключение, настройки, пауза, инвентарь,
HUD, чат, консоль) состоят из виджетов этого файла, поэтому любой из них можно двигать, менять и удалять.
Типы виджетов: panel, rect, image, label, button, field, input, list, grid, hotbar, health, crosshair,
progress, log, itemname, hudlines, skinpreview. Необязательные цвета: bg, border, border_w, row_bg, row_border;
skin="none" у кнопки и row_skin="none" у списка убирают текстуру. Поле parent игра игнорирует (иерархия — для редактора). Подробности — в voxel/uidefaults.py."""
import json
import logging
import os
import time

import numpy as np
from PIL import Image

from . import hud
from . import uidefaults as D
from .blocks import (AIR, NAMES, DESC, CATEGORIES, ITEMS, EMIT_LVL, STONE, GRASS, PLANKS, TORCH, SNOW, WATER,
                     WOOD, POPPY, DOOR, BRICK, LEAVES, BED)
from .config import ROOT, RES, asset_dirs, find_asset
from .protocol import PROTOCOL, VERSION
from .ui import WOOD_DARK, WOOD_BORDER, WOOD_BORDER_LIGHT

LOG = logging.getLogger("pyvoxel")

DW, DH = float(D.DW), float(D.DH)           # опорное разрешение раскладки
PATH = os.path.join(ROOT, "layouts", "ui.json")          # куда пишет редактор
TEX_DIR = os.path.join(ROOT, "textures")
TEX_DIRS = asset_dirs("textures")


def layout_path():
    """ui.json рядом с exe (правки пользователя) либо вшитый в сборку."""
    return find_asset("layouts", "ui.json")
TEX_ID = {"normal": 3.0, "large": 4.0, "small": 5.0, "square": 6.0}
LIVE_SETTINGS = ("fov", "sensitivity", "volume", "view_bob", "particles")
TABS = [GRASS, PLANKS, TORCH, SNOW, WATER, WOOD, POPPY, DOOR]
RECIPES = (("planks", WOOD, 4, "Доски", ((WOOD, 1),)),
           ("brick", BRICK, 1, "Кирпич", ((STONE, 2),)),
           ("door", DOOR, 1, "Дверь", ((PLANKS, 4),)),
           ("bed", BED, 1, "Кровать", ((PLANKS, 3), (LEAVES, 2))))
LEVEL_COL = hud.LEVEL_COL


def resolve(wd, W, H):
    """Левый/верхний угол и размер виджета в пикселях окна (y сверху). Копия есть в editor.py."""
    u = min(W / DW, H / DH)
    if wd.get("stretch"):
        return 0.0, 0.0, float(W), float(H), u
    w, h = wd.get("w", 100) * u, wd.get("h", 40) * u
    a = wd.get("anchor", "c")
    v = 0 if a[0] == "t" else 1 if a[0] == "b" else .5
    k = 0 if a[-1] == "l" else 1 if a[-1] == "r" else .5
    return W * k + wd.get("x", 0) * u - w * k, H * v + wd.get("y", 0) * u - h * v, w, h, u


def wcol(wd, key, default=None):
    """Цвет из виджета (список RGBA) -> кортеж, либо default."""
    v = wd.get(key)
    if not v:
        return default
    try:
        c = [int(x) for x in v]
        return tuple((c + [255] * 4)[:4])
    except (TypeError, ValueError):
        return default


def lighten(c, k=0.3):
    return tuple(min(255, int(v + (255 - v) * k)) for v in c[:3]) + (c[3] if len(c) > 3 else 255,)


def parse_action(action):
    """'set:rd:-1' -> ('set', 'rd', -1); 'resume' -> 'resume'."""
    if ":" not in action:
        return action
    out = []
    for part in action.split(":"):
        try:
            out.append(int(part))
        except ValueError:
            out.append(part)
    return tuple(out)


class _Safe(dict):
    def __missing__(self, key):
        return ""


def fmt(text, vals):
    if "{" not in text:
        return text
    try:
        return text.format_map(_Safe(vals))
    except Exception:
        return text


def values(g):
    """Подстановки {имя} для текстов и условия show_if."""
    cfg = g.cfg
    dots = "." * (int(time.time() * 2) % 4)
    skin = os.path.basename(getattr(g.viewmodel, "skin_path", "") or "default_skin.png")
    hov = getattr(g, "hover_item", None)
    cur = g.hotbar[g.sel]
    shown = hov if hov is not None else (cur if cur != AIR else STONE)
    creative = getattr(g, "gamemode", "survival") == "creative"
    n = len(getattr(g, "world_entries", ()))
    vis = getattr(g, "_vis_worlds", 5)
    scroll = getattr(g, "world_scroll", 0)
    return {
        "nick": cfg.get("nick", "Player"), "rd": "%d чанков" % g.rend.rd, "sens": "%.2f" % cfg["sensitivity"],
        "fov": "%s°" % cfg["fov"], "volume": "{:.0%}".format(cfg["volume"]),
        "particles": "вкл" if cfg.get("particles") else "выкл", "bob": "вкл" if cfg.get("view_bob", True) else "выкл",
        "skin": skin[:34], "version": VERSION, "fps": "%d" % g.fps,
        "mp_error": g.mp_error, "mp_hint": "", "lan_status": g.lan.error or ("поиск" + dots),
        "conn_text": g.conn_text, "conn_status": g.conn_status + dots, "world_error": g.world_error,
        "world_scroll_info": ("%d-%d из %d · колесо мыши для прокрутки" % (scroll + 1, min(n, scroll + vis), n)) if n > vis else "",
        "item_name": NAMES[shown], "item_desc": DESC.get(shown, ""),
        "inv_hint": "ЛКМ - поместить блок в выбранный слот" if creative and hov is not None
        else "ЛКМ по ячейке сумки - обмен с выбранным слотом",
        "server_name": g.server_name, "ping": str(g.ping_ms), "gamemode": g.gamemode,
        "world_name": g.active_world_name,
        # служебные значения для active="ключ=значение"
        "world_type": g.world_type,
    }


class LayoutManager:
    def __init__(self, g):
        self.g = g
        self.data = {"scenes": {}, "settings": {}}
        self._mt = self._tex_mt = None
        self._next = 0.0
        self._warned = set()
        self._img = {}
        self._img_key = None
        self.update(force=True)

    # ---- горячая перезагрузка
    def update(self, force=False):
        now = time.perf_counter()
        if now < self._next and not force:
            return
        self._next = now + 0.4
        try:
            mt = os.stat(layout_path()).st_mtime_ns
        except OSError:
            mt = None
        if mt != self._mt or force and not self.data["scenes"]:
            self._mt = mt
            self._load()
        try:
            tm = tuple(sorted((os.path.join(d, f), os.stat(os.path.join(d, f)).st_mtime_ns)
                              for d in TEX_DIRS if os.path.isdir(d)
                              for f in os.listdir(d) if f.lower().endswith(".png")))
        except OSError:
            tm = ()
        if tm != self._tex_mt:
            first, self._tex_mt = self._tex_mt is None, tm
            if not first:
                try:
                    self.g.ui._load_button_textures()
                    self.g.ui._load_slot_texture()
                except Exception:
                    pass
        try:                                         # текстуры блоков из редактора применяем на лету
            from . import atlas as _atlas
            st = _atlas.blocks_stamp()
            if getattr(self, "_blocks_stamp", None) is None:
                self._blocks_stamp = st
            elif st != self._blocks_stamp:
                self._blocks_stamp = st
                arr = _atlas.make_atlas()
                self.g.rend.atlas_tex.write(np.ascontiguousarray(arr[::-1]).tobytes())
        except Exception as exc:
            if ("atlas",) not in self._warned:
                self._warned.add(("atlas",))
                LOG.warning("Атлас блоков не обновлён: %s", exc)
        try:
            self._sync_images()
        except Exception as exc:
            if ("sync",) not in self._warned:
                self._warned.add(("sync",))
                LOG.warning("Картинки интерфейса: %s", exc)

    def _load(self):
        data = {}
        try:
            with open(layout_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data.get("scenes"), dict):
                data = {}
        except OSError:
            data = {}
        except ValueError:
            return                                   # файл пишется/битый — оставляем прошлую версию
        scenes = data.setdefault("scenes", {})
        for name in D.SCENES:                        # пустые/отсутствующие сцены берём из стандартных
            sc = scenes.get(name)
            if not sc or (not sc.get("widgets") and not sc.get("replace")):
                scenes[name] = D.default_scene(name)
        self.data = data
        for k, v in (data.get("settings") or {}).items():
            if k in LIVE_SETTINGS:
                self.g.cfg[k] = v
        self._img_key = None                         # набор картинок мог измениться

    # ---- пользовательские картинки (виджет image)
    @staticmethod
    def _img_path(src):
        src = os.path.expanduser(str(src))
        return src if os.path.isabs(src) else find_asset(*src.replace("\\", "/").split("/"))

    def _sync_images(self):
        srcs = set()
        for sc in self.data.get("scenes", {}).values():
            for wd in sc.get("widgets", []):
                if wd.get("type") == "image" and wd.get("src"):
                    srcs.add(str(wd["src"]))
        key = []
        for src in sorted(srcs):
            try:
                st = os.stat(self._img_path(src))
                key.append((src, st.st_mtime_ns, st.st_size))
            except OSError:
                key.append((src, 0, 0))
        key = tuple(key)
        if key == self._img_key:
            return
        self._img_key = key
        items = []
        for src, mt, _ in key:
            if not mt:
                continue
            try:
                im = Image.open(self._img_path(src)).convert("RGBA")
                im.load()
            except Exception as exc:
                if ("img", src) not in self._warned:
                    self._warned.add(("img", src))
                    LOG.warning("Картинка %s не загружена: %s", src, exc)
                continue
            m = max(im.size)
            if m > 2048:
                k = 2048.0 / m
                im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
            items.append((src, im))
        self._img = {}
        if not items:
            self.g.ui.set_user_atlas(None)
            return
        AW, pad = 4096, 2
        items.sort(key=lambda t: -t[1].height)
        x = y = row_h = 0
        placed = []
        for src, im in items:
            w, h = im.size[0] + 2 * pad, im.size[1] + 2 * pad
            if x + w > AW:
                x, y, row_h = 0, y + row_h, 0
            placed.append((src, im, x, y))
            x += w
            row_h = max(row_h, h)
        AH = y + row_h
        if AH > 8192:
            LOG.warning("Картинки не помещаются в атлас (%d px по высоте) — часть не будет показана", AH)
            AH = 8192
        atlas = Image.new("RGBA", (AW, max(1, AH)), (0, 0, 0, 0))
        for src, im, px, py in placed:
            if py + im.height + 2 * pad > AH:
                continue
            ox, oy = px + pad, py + pad
            atlas.paste(im, (ox, oy))
            for dx in range(1, pad + 1):                 # края дублируем, чтобы не было швов при сглаживании
                atlas.paste(im.crop((0, 0, 1, im.height)), (ox - dx, oy))
                atlas.paste(im.crop((im.width - 1, 0, im.width, im.height)), (ox + im.width - 1 + dx, oy))
            for dy in range(1, pad + 1):
                atlas.paste(atlas.crop((ox - pad, oy, ox + im.width + pad, oy + 1)), (ox - pad, oy - dy))
                atlas.paste(atlas.crop((ox - pad, oy + im.height - 1, ox + im.width + pad, oy + im.height)),
                            (ox - pad, oy + im.height - 1 + dy))
            self._img[src] = (ox / AW, 1.0 - (oy + im.height) / atlas.height,
                              (ox + im.width) / AW, 1.0 - oy / atlas.height, im.width, im.height)
        self.g.ui.set_user_atlas(atlas)

    # ---- отрисовка
    def replaces(self, scene):
        return bool(self.data["scenes"].get(scene, {}).get("replace"))

    def draw(self, g, ui, scene):
        sc = self.data["scenes"].get(scene)
        if not sc:
            return
        W, H = g.width, g.height
        vals = values(g)
        widgets = sc.get("widgets", [])
        byid = {w.get("id"): w for w in widgets}

        def shown(wd, depth=0):                      # скрытый родитель (Unity-иерархия) скрывает и потомков
            if not wd.get("visible", True) or not self._cond(wd, g, vals):
                return False
            p = byid.get(wd.get("parent"))
            return depth > 16 or p is None or p is wd or shown(p, depth + 1)

        for wd in widgets:
            if not shown(wd):
                continue
            try:
                self._widget(g, ui, wd, W, H, vals)
            except Exception as exc:                 # один сломанный виджет не должен ронять кадр
                key = (scene, wd.get("id"))
                if key not in self._warned:
                    self._warned.add(key)
                    LOG.warning("Виджет %s/%s не нарисован: %s", scene, wd.get("id"), exc)

    @staticmethod
    def _cond(wd, g, vals):
        st = wd.get("states")
        if st:
            if isinstance(st, str):
                st = [s.strip() for s in st.split(",")]
            if g.state not in st:
                return False
        mode = wd.get("mode")
        if mode and getattr(g, "gamemode", "survival") != mode:
            return False
        si = wd.get("show_if")
        if si:
            neg = si.startswith("!")
            ok = bool(vals.get(si.lstrip("!"), ""))
            if ok == neg:
                return False
        return True

    @staticmethod
    def _active(wd, vals):
        a = wd.get("active")
        if not a or "=" not in a:
            return False
        k, v = a.split("=", 1)
        return str(vals.get(k.strip(), "")) == v.strip()

    def _widget(self, g, ui, wd, W, H, vals):
        left, top, w, h, u = resolve(wd, W, H)
        x, y = left, H - top - h                       # OpenGL: y снизу
        t = wd.get("type", "label")
        col = tuple(int(c) for c in wd.get("color", (255, 245, 232, 255)))
        size = max(6.0, float(wd.get("size", 12)) * u)
        text = fmt(str(wd.get("text", "")), vals)
        fn = getattr(self, "_w_" + t, None)
        if fn is not None:
            fn(g, ui, wd, x, y, w, h, u, col, size, text, vals)

    # ---------------------------------------------------------------- базовые
    def _w_panel(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        bg, br = wcol(wd, "bg"), wcol(wd, "border")
        if bg is None and br is None and wd.get("skin") != "none":
            hud.panel(ui, x, y, w, h)
            return
        bw = max(0.0, float(wd.get("border_w", 2))) * u
        ui.rect(x, y, w, h, bg if bg is not None else (42, 27, 19, 245))
        if bw > 0 and (br is not None or bg is None):
            ui.border(x, y, w, h, bw, br if br is not None else WOOD_BORDER)

    def _w_image(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        info = self._img.get(str(wd.get("src", "")))
        if not info:
            return
        u0, vb, u1, vt, iw, ih = info
        tint = wcol(wd, "color", (255, 255, 255, 255))
        fit = wd.get("fit", "stretch")
        if fit == "contain" and iw > 0 and ih > 0:
            k = min(w / iw, h / ih)
            nw, nh = iw * k, ih * k
            x, y, w, h = x + (w - nw) / 2, y + (h - nh) / 2, nw, nh
        elif fit == "cover" and iw > 0 and ih > 0:
            k = max(w / iw, h / ih)
            cw, ch = w / (iw * k), h / (ih * k)               # доля картинки, которая видна
            mu, mv = (u1 - u0) * (1 - cw) / 2, (vt - vb) * (1 - ch) / 2
            u0, u1, vb, vt = u0 + mu, u1 - mu, vb + mv, vt - mv
        ui.user_quad(x, y, w, h, (u0, vb, u1, vt), tint)

    def _w_rect(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        c2 = wd.get("color2")
        ui.rect(x, y, w, h, col, tuple(int(c) for c in c2) if c2 else None)

    def _w_label(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        al = wd.get("align") or "center"
        tx = x if al == "left" else x + w if al == "right" else x + w / 2
        ui.text(text, tx, y + h / 2, size, col, al, "center", bold=bool(wd.get("bold")), shadow=True)

    def _w_button(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        action = wd.get("action") or wd.get("id", "")
        ident = parse_action(action)
        skin = wd.get("skin") or "auto"
        active = self._active(wd, vals)
        if skin == "none":
            ui.button(ident, x, y, w, h, text, size, accent=bool(wd.get("accent")) or active, plain=True,
                      bg=wcol(wd, "bg"), border=wcol(wd, "border"), fg=col, border_w=max(0.0, float(wd.get("border_w", 2))) * u)
        elif skin not in TEX_ID or ui.button_textures.get(skin) is None:
            ui.button(ident, x, y, w, h, text, size, accent=bool(wd.get("accent")) or active, fg=col)
        else:
            mx, my = ui.mouse
            hov = x <= mx <= x + w and y <= my <= y + h
            ui._textured_quad(x, y, w, h, TEX_ID[skin], (255, 239, 218, 255) if hov else (255, 255, 255, 255))
            ui.text(text, x + w / 2, y + h / 2, size, (38, 25, 17, 255) if hov else col, "center", "center")
            ui.areas.append((ident, x, y, w, h))
        if active:
            ui.border(x - 2, y - 2, w + 4, h + 4, max(2.0, 3 * u), WOOD_BORDER_LIGHT)

    # ---------------------------------------------------------------- ввод
    def _w_field(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        bind = wd.get("bind", "")
        hint = wd.get("hint", "")
        kind, _, name = bind.partition(".")
        kw = dict(bg=wcol(wd, "bg"), border=wcol(wd, "border"), fg=col)
        if kind == "mp":
            ui.field(("field", name), x, y, w, h, g.mp.get(name, ""), g.mp_focus == name, hint, **kw)
        elif kind == "cfg":
            ui.field(("settings_field", name), x, y, w, h, str(g.cfg.get(name, "")),
                     getattr(g, "settings_focus", "") == name, hint, **kw)
        elif kind == "world":
            ui.field(("world_field", name), x, y, w, h, g.world_form.get(name, ""), g.world_focus == name, hint, **kw)

    def _w_input(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        bind = wd.get("bind", "chat")
        fs = float(wd.get("size", 11)) * u
        if bind == "console":
            caret = "|" if int(time.time() * 2) % 2 == 0 else ""
            ui.rect(x, y, w, h, wcol(wd, "bg", (42, 27, 19, 255)))
            ui.border(x, y, w, h, max(1.0, u), wcol(wd, "border", WOOD_BORDER))
            ui.text("> " + g.console.input + caret, x + 8 * u, y + h / 2, fs, col, "left", "center")
        else:
            caret = "▏" if int(time.time() * 2) % 2 == 0 else ""
            ui.rect(x, y, w, h, wcol(wd, "bg", (22, 18, 16, 255)))
            ui.border(x, y, w, h, max(1.0, u), wcol(wd, "border", WOOD_BORDER_LIGHT))
            ui.text(g.chat_input + caret, x + 9 * u, y + h / 2, fs, col, "left", "center")

    # ---------------------------------------------------------------- списки
    def _w_list(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        rh, gp = float(wd.get("row_h", 54)) * u, float(wd.get("gap", 6)) * u
        src = wd.get("source", "servers")
        if src == "worlds":
            vis = max(1, int((h + gp) // (rh + gp)))
            g._vis_worlds = vis
            if wd.get("box") or wcol(wd, "bg") is not None:
                ui.rect(x, y, w, h, wcol(wd, "bg", WOOD_DARK))
                ui.border(x, y, w, h, 2, wcol(wd, "border", WOOD_BORDER))
            worlds = g.world_entries
            g.world_scroll = max(0, min(g.world_scroll, max(0, len(worlds) - vis)))
            if not worlds:
                ui.text(wd.get("empty_text", ""), x + w / 2, y + h - 36 * u, size * 1.2, D.TEXT2, "center", "center")
            for row in range(vis):
                idx = g.world_scroll + row
                if idx >= len(worlds):
                    break
                item = worlds[idx]
                ry = y + h - (row + 1) * rh - row * gp
                label = "%s   ·   %s   ·   seed %s" % (item["name"], item["type"], item["seed"])
                if wd.get("row_skin") == "none":                  # строки без текстуры кнопки
                    ui.button(("world", item["id"]), x, ry, w, rh, label, size, plain=True,
                              bg=wcol(wd, "row_bg"), border=wcol(wd, "row_border"), fg=col)
                else:
                    ui.button(("world", item["id"]), x, ry, w, rh, label, size, fg=col)
            return
        # серверы локальной сети
        pad = 6 * u
        vis = max(1, int((h - 2 * pad + gp) // (rh + gp)))
        g._vis_servers = vis
        ui.rect(x, y, w, h, wcol(wd, "bg", WOOD_DARK))
        ui.border(x, y, w, h, 2, wcol(wd, "border", WOOD_BORDER))
        row_bg, row_br = wcol(wd, "row_bg"), wcol(wd, "row_border")
        servers = g.lan.list()
        n = len(servers)
        g.srv_scroll = max(0, min(g.srv_scroll, max(0, n - vis)))
        mx, my = ui.mouse
        if n == 0:
            cy = y + h / 2
            ui.text(wd.get("empty_text", ""), x + w / 2, cy + 12 * u, size * 1.1, D.TEXT, "center", "center", bold=True)
            ui.text(wd.get("empty_hint", ""), x + w / 2, cy - 12 * u, size * .85, D.TEXT2, "center", "center")
        for i in range(vis):
            idx = g.srv_scroll + i
            if idx >= n:
                break
            s = servers[idx]
            ry = y + h - pad - (i + 1) * rh - i * gp
            rx, rw = x + pad, w - 2 * pad
            sel = g.mp_sel == s["sid"]
            hov = rx <= mx <= rx + rw and ry <= my <= ry + rh
            if row_bg is not None:
                bg = lighten(row_bg, 0.3) if sel else lighten(row_bg, 0.15) if hov else row_bg
            else:
                bg = (105, 72, 49, 230) if sel else (76, 49, 33, 220) if hov else (42, 27, 19, 220)
            ui.rect(rx, ry, rw, rh, bg)
            ui.border(rx, ry, rw, rh, 1, row_br if row_br is not None else (WOOD_BORDER_LIGHT if sel or hov else WOOD_BORDER))
            ok = s["proto"] == PROTOCOL
            ui.rect(rx + 12 * u, ry + rh - 25 * u, 8 * u, 8 * u, (100, 220, 125, 255) if ok else (255, 115, 95, 255))
            ui.text(s["name"], rx + 30 * u, ry + rh - 25 * u, size, D.TEXT, bold=True)
            ui.text(s["motd"] if ok else "другая версия протокола", rx + 30 * u, ry + 11 * u, size * .85,
                    D.TEXT2 if ok else D.ERR)
            ui.text("%s/%s" % (s["players"], s["max"]), rx + rw - 14 * u, ry + rh - 25 * u, size, D.TEXT, "right")
            ui.text("%s:%s" % (s["ip"], s["port"]), rx + rw - 14 * u, ry + 11 * u, size * .85, D.TEXT2, "right")
            ui.areas.append((("srv", idx), rx, ry, rw, rh))
        if n > vis:
            th = h * vis / n
            ty = y + h - th - (h - th) * g.srv_scroll / (n - vis)
            ui.rect(x + w - 5 * u, ty, 3 * u, th, WOOD_BORDER_LIGHT)

    def _w_grid(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        src = wd.get("source", "bag")
        cell, gap = float(wd.get("cell", 40)) * u, float(wd.get("gap", 5)) * u
        ch = float(wd.get("cell_h", wd.get("cell", 40))) * u
        cols = max(1, int(wd.get("cols", 9)))
        rows = max(1, int((h + gap) // (ch + gap)))
        top = y + h                                   # верхняя граница (y снизу)
        mx, my = ui.mouse
        creative = getattr(g, "gamemode", "survival") == "creative"

        def pos(i):
            r, c = divmod(i, cols)
            return r, x + c * (cell + gap), top - (r + 1) * ch - r * gap

        if src == "tabs":
            for i, block in enumerate(TABS):
                r, cx, cy = pos(i)
                if r < rows:
                    hud.acrylic_icon_button(ui, ("tab", i), cx, cy, min(cell, ch), block, i == g.inv_tab)
        elif src == "creative":
            items = ITEMS if g.inv_tab == 0 else CATEGORIES[min(g.inv_tab - 1, len(CATEGORIES) - 1)][1]
            g.hover_item = None
            for i, block in enumerate(items):
                r, cx, cy = pos(i)
                if r >= rows:
                    break
                hover = cx <= mx <= cx + cell and cy <= my <= cy + ch
                if hover:
                    g.hover_item = block
                hud.acrylic_slot(ui, cx, cy, cell, block, block == g.hotbar[g.sel], hover, 64)
                ui.areas.append((("item", block), cx, cy, cell, ch))
        elif src == "bag":
            for i, block in enumerate(g.main_inventory):
                r, cx, cy = pos(i)
                if r >= rows:
                    break
                hover = cx <= mx <= cx + cell and cy <= my <= cy + ch
                hud.acrylic_slot(ui, cx, cy, cell, block, hover=hover, count=g.main_counts[i])
                ui.areas.append((("bag_slot", i), cx, cy, cell, ch))
        elif src == "hotbar_slots":
            for i, block in enumerate(g.hotbar):
                r, cx, cy = pos(i)
                if r >= rows:
                    break
                hover = cx <= mx <= cx + cell and cy <= my <= cy + ch
                count = g.hotbar_counts[i] if not creative else 64
                hud.acrylic_slot(ui, cx, cy, cell, block, i == g.sel, hover, count)
                ui.areas.append((("slot", i), cx, cy, cell, ch))
        elif src == "recipes":
            for i, (rid, output, amount, label, ingredients) in enumerate(RECIPES):
                r, cx, cy = pos(i)
                if r >= rows:
                    break
                hud._craft_card(g, ui, ("craft", rid), cx, cy, cell, ch, output, amount, label, ingredients, u)

    # ---------------------------------------------------------------- HUD
    def _w_hotbar(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        s = h
        gap = max(0.0, (w - 9 * s) / 8)
        survival = getattr(g, "gamemode", "creative") == "survival"
        for i, b in enumerate(g.hotbar):
            sx = x + i * (s + gap)
            hud.slot(ui, sx, y, s, b, i == g.sel, str(i + 1))
            if survival:
                count = int(g.hotbar_counts[i])
                if count > 0:
                    ui.text(str(count), sx + s - 4 * u, y + 4 * u, 9 * u, (255, 255, 255, 255), "right", bold=True, shadow=True)

    def _w_itemname(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        age = time.time() - g.sel_changed
        if age >= 2.2:
            return
        a = int(255 * min(1.0, (2.2 - age) / 0.6))
        b = g.hotbar[g.sel]
        ui.text(NAMES[b], x + w / 2, y + h * .68, 13 * u, (255, 245, 232, a), "center", "center", bold=True, shadow=True)
        if EMIT_LVL[b] > 0:
            ui.text("свет %d" % int(EMIT_LVL[b]), x + w / 2, y + h * .2, 10 * u, (*hud.tint_rgb(b)[:3], a), "center", "center", shadow=True)

    def _w_health(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        health = max(0.0, min(float(getattr(g.player, "max_health", 20.0)), float(getattr(g.player, "health", 20.0))))
        n = 20
        cell_w = w / (n + (n - 1) * 2 / 7)
        gap = cell_w * 2 / 7
        k = h / 9.0
        full = wcol(wd, "color") if "color" in wd and wd.get("color") != [255, 245, 232, 255] else None
        full = full or (196, 48, 61, 255)
        shine = lighten(full, 0.45)
        ui.rect(x - 4 * k, y - 3 * k, w + 8 * k, h + 6 * k, wcol(wd, "bg", (16, 13, 18, 225)))
        ui.border(x - 4 * k, y - 3 * k, w + 8 * k, h + 6 * k, max(1.0, 1.5 * k), (102, 67, 56, 255))
        for i in range(n):
            cx = x + i * (cell_w + gap)
            ui.rect(cx, y, cell_w, h, (58, 31, 37, 255))
            if health > i:
                ratio = min(1.0, health - i)
                fw = max(0.0, (cell_w - 2 * k) * ratio)
                ui.rect(cx + k, y + k, fw, h - 2 * k, full)
                if fw > 2 * k:
                    ui.rect(cx + k, y + h - 3 * k, fw, k, shine)

    def _w_crosshair(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        cx, cy = x + w / 2, y + h / 2
        k = w / 18.0
        c = (255, 214, 120, 255) if g.target is not None else tuple(col)
        arms = ((-9, -1, 6, 2), (3, -1, 6, 2), (-1, 3, 2, 6), (-1, -9, 2, 6))
        for dx, dy, aw, ah in arms:
            ui.rect(cx + dx * k - 1, cy + dy * k - 1, aw * k + 2, ah * k + 2, (0, 0, 0, 180))
        for dx, dy, aw, ah in arms:
            ui.rect(cx + dx * k, cy + dy * k, aw * k, ah * k, c)
        ui.rect(cx - 1, cy - 1, 2, 2, c)

    def _w_progress(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        if wd.get("bind") == "mods":
            if g.mods_total <= 0:
                return
            frac = min(1.0, g.mods_got / g.mods_total)
            ui.rect(x, y, w, h, wcol(wd, "bg", (42, 27, 19, 255)))
            ui.border(x, y, w, h, 1, wcol(wd, "border", WOOD_BORDER))
            ui.rect(x, y, w * frac, h, wcol(wd, "color", WOOD_BORDER_LIGHT))
            return
        if not (getattr(g, "_breaking", False) and getattr(g, "_break_target", None) is not None):
            return
        progress = max(0.0, min(1.0, float(getattr(g, "_break_progress", 0.0))))
        ui.rect(x - 3 * u, y - 3 * u, w + 6 * u, h + 6 * u, wcol(wd, "bg", (18, 14, 15, 220)))
        ui.border(x - 3 * u, y - 3 * u, w + 6 * u, h + 6 * u, u, wcol(wd, "border", (118, 86, 63, 255)))
        ui.rect(x, y, w * progress, h, wcol(wd, "color", (215, 151, 73, 255)))

    def _w_hudlines(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        if not g.show_hud:
            return
        for i, line in enumerate(g.hud_lines):
            if isinstance(line, tuple):
                line = line[-1]
            ui.text(line, x, y + h - 10 * u - i * 16 * u, 10 * u, col, "left", "center", shadow=True)

    def _w_log(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        src = wd.get("source", "console")
        rh = (20.0 if src == "chat" else 17.0) * u
        rows = max(1, int(h // rh))
        if src == "recent":
            now = time.time()
            lines = g.console.recent(6.0, rows)
            for i, (t, lvl, line) in enumerate(reversed(lines)):
                a = int(max(0, min(255, 255 * min(1.0, (6.0 - (now - t)) / 1.5))))
                c = LEVEL_COL.get(lvl, (255, 245, 232))
                ui.text(line, x, y + rh / 2 + i * rh, 10 * u, (*c, a), "left", "center", shadow=True)
        elif src == "chat":
            allm = list(getattr(g, "chat_messages", ()))
            scroll = max(0, int(getattr(g, "chat_scroll", 0)))
            end = max(0, len(allm) - scroll)
            lines = allm[max(0, end - rows):end]
            for i, (stamp, nick, message) in enumerate(reversed(lines)):
                yy = y + rh / 2 + i * rh
                age = max(0.0, time.time() - stamp)
                alpha = 255 if age < 90 else max(120, int(255 - (age - 90) * 1.2))
                ui.text("%s:" % nick, x, yy, 9 * u, (225, 177, 119, alpha), "left", "center", bold=True)
                ui.text(message, x + 70 * u, yy, 9 * u, (240, 235, 224, alpha), "left", "center", width=int(max(10, w - 84 * u)))
        else:
            with g.console._lock:
                lines = list(g.console.lines)
            g.console.scroll = max(0, min(g.console.scroll, max(0, len(lines) - rows)))
            end = len(lines) - g.console.scroll
            view = lines[max(0, end - rows):end]
            for i, (t, lvl, line) in enumerate(view):
                yy = y + rh / 2 + (len(view) - 1 - i) * rh
                c = LEVEL_COL.get(lvl, (255, 245, 232))
                ui.text(time.strftime("%H:%M:%S", time.localtime(t)), x + 4 * u, yy, 9 * u, (174, 146, 121, 255), "left", "center")
                ui.text(line, x + 68 * u, yy, 10 * u, (*c, 255), "left", "center")

    def _w_skinpreview(self, g, ui, wd, x, y, w, h, u, col, size, text, vals):
        ui.flush(reset=True)                           # панель надо сбросить до очистки depth в превью
        sc = ui.sc
        g.remote.draw_preview(g.viewmodel.skin_texture, g.get_framebuffer_size(),
                              (int(x * sc), int(y * sc), int(w * sc), int(h * sc)), g.viewmodel.skin_legacy)
