"""Данные интерфейса (layout.json): общий код для игры и редактора Acrylic Studio.

Модуль не импортирует pyglet/moderngl, поэтому его же использует редактор.
Координаты в файле — «дизайнерские» пиксели от якоря экрана, y растёт ВНИЗ.
Реальный размер = значение * u, где u считается так же, как в игре (ui_scale).
"""
import copy
import json
import os
import time

# якорь -> (доля ширины, доля высоты сверху)
ANCHORS = {
    "tl": (0.0, 0.0), "t": (0.5, 0.0), "tr": (1.0, 0.0),
    "l": (0.0, 0.5), "c": (0.5, 0.5), "r": (1.0, 0.5),
    "bl": (0.0, 1.0), "b": (0.5, 1.0), "br": (1.0, 1.0),
}
TYPES = ("button", "text", "rect", "panel", "image")
ACTIONS = ("", "resume", "inventory", "settings", "back", "console", "quit", "leave",
           "singleplayer", "multiplayer")
SCREENS = {
    "menu": "Главное меню",
    "pause": "Пауза",
    "hud": "Игровой HUD (поверх)",
}
# экраны, которые ЗАМЕНЯЮТ стандартные; остальные рисуются поверх
REPLACE_SCREENS = ("menu", "pause")
TEXTURE_KEYS = ("auto", "normal", "large", "small", "square")

TEXT = [255, 245, 232, 255]
TEXT_SECONDARY = [218, 190, 160, 255]


def ui_scale(w, h):
    """Тот же масштаб, что у voxel.hud.scale(g)."""
    return max(0.55, min(1.0, w / 900.0, h / 640.0))


def button_texture_key(w, h, u):
    """Какую из 4 текстур кнопки выбирает игра (w, h — уже в пикселях)."""
    ratio = w / max(1, h)
    if 0.78 <= ratio <= 1.25:
        return "square"
    if h <= 32 * u or w <= 145 * u:
        return "small"
    if h >= 60 * u or w >= 400 * u:
        return "large"
    return "normal"


def new_element(kind="button", **kw):
    el = {"id": f"{kind}_{int(time.time() * 1000) % 100000}", "type": kind, "anchor": "c",
          "x": 0, "y": 0, "w": 200, "h": 44, "fill": False, "text": "", "size": 12,
          "color": list(TEXT), "color2": None, "align": "center", "bold": False,
          "shadow": False, "texture": "auto", "action": ""}
    if kind == "button":
        el["text"] = "Кнопка"
    elif kind == "text":
        el.update(text="Текст", w=0, h=0)
    elif kind == "rect":
        el.update(color=[0, 0, 0, 120], w=200, h=100)
    elif kind == "panel":
        el.update(w=300, h=200)
    elif kind == "image":
        el.update(w=96, h=96, color=[255, 255, 255, 255])
    el.update(kw)
    return el


def _btn(i, y, text, action, w=320, h=48):
    return new_element("button", id=i, y=y, w=w, h=h, text=text, action=action)


def default_layout():
    """Копия того, как сейчас выглядят меню и пауза (для окна 1280x720)."""
    menu = [
        new_element("rect", id="dim", fill=True, color=[0, 0, 0, 100], color2=[0, 0, 0, 175]),
        new_element("text", id="title_shadow", y=-190, x=3, text="ACRYLIC", size=60, bold=True,
                    color=[0, 0, 0, 255]),
        new_element("text", id="title", y=-187, text="ACRYLIC", size=60, bold=True),
        new_element("rect", id="title_line", y=-150, w=300, h=2, color=[196, 154, 108, 255]),
        new_element("text", id="subtitle", y=-130, text="воксельная песочница · игра по сети",
                    size=11, color=list(TEXT_SECONDARY)),
        new_element("panel", id="panel", y=72, w=376, h=290),
        _btn("btn_single", -21, "Одиночная игра", "singleplayer"),
        _btn("btn_multi", 41, "Сетевая игра", "multiplayer"),
        _btn("btn_settings", 103, "Настройки", "settings"),
        _btn("btn_quit", 165, "Выйти из игры", "quit"),
        new_element("text", id="version", anchor="bl", x=14, y=-12, text="Acrylic {version}", size=9,
                    color=list(TEXT_SECONDARY), align="left"),
    ]
    pause = [
        new_element("rect", id="dim", fill=True, color=[0, 0, 0, 185]),
        new_element("panel", id="panel", w=380, h=468),
        new_element("text", id="title", y=-182, text="ACRYLIC", size=26, bold=True),
        new_element("text", id="subtitle", y=-158, text="пауза", size=11, color=list(TEXT_SECONDARY)),
    ]
    for i, (text, act) in enumerate((("Продолжить", "resume"), ("Инвентарь", "inventory"),
                                     ("Настройки", "settings"), ("Консоль", "console"),
                                     ("В главное меню", "leave"), ("Выйти из игры", "quit"))):
        pause.append(_btn(f"btn_{act}", -112 + 58 * i, text, act, w=300, h=44))
    return {"version": 1, "screens": {
        "menu": {"enabled": True, "elements": menu},
        "pause": {"enabled": True, "elements": pause},
        "hud": {"enabled": True, "elements": []},
    }}


def resolve(el, w, h, u):
    """-> (left, top, width, height) в пикселях окна, начало координат сверху-слева."""
    if el.get("fill"):
        return 0.0, 0.0, float(w), float(h)
    fx, fy = ANCHORS.get(el.get("anchor", "c"), (0.5, 0.5))
    cx = fx * w + float(el.get("x", 0)) * u
    cy = fy * h + float(el.get("y", 0)) * u
    ew, eh = float(el.get("w", 0)) * u, float(el.get("h", 0)) * u
    return cx - ew / 2, cy - eh / 2, ew, eh


def text_pos(el, w, h, u):
    """Точка привязки текста (cx, cy сверху-слева)."""
    fx, fy = ANCHORS.get(el.get("anchor", "c"), (0.5, 0.5))
    return fx * w + float(el.get("x", 0)) * u, fy * h + float(el.get("y", 0)) * u


def font_px(size, u):
    return max(6, int(round(float(size) * u)))


def clean_color(c, default=None):
    try:
        c = [max(0, min(255, int(v))) for v in c]
        if len(c) == 3:
            c.append(255)
        return tuple(c[:4]) if len(c) == 4 else default
    except (TypeError, ValueError):
        return default


def load_file(path):
    """-> (data, error). При ошибке возвращает прежние/стандартные данные нельзя — решает вызывающий."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data.get("screens"), dict):
            raise ValueError("нет секции screens")
        return data, ""
    except (OSError, ValueError) as e:
        return None, str(e)


def save_file(path, data):
    """Атомарная запись: игра никогда не прочитает наполовину записанный файл."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


class LiveLayout:
    """Хранит раскладку в игре и сам подхватывает изменения файла (горячая перезагрузка)."""

    def __init__(self, path):
        self.path = path
        self.data = default_layout()
        self.error = ""
        self._mtime = None
        self._next = 0.0
        if os.path.isfile(path):
            self.reload()
        else:
            try:
                save_file(path, self.data)           # создаём файл, чтобы редактору было что открывать
                self._mtime = os.path.getmtime(path)
            except OSError:
                pass

    def reload(self):
        try:
            self._mtime = os.path.getmtime(self.path)
        except OSError:
            return
        data, err = load_file(self.path)
        if data is None:
            self.error = err                         # оставляем последнюю рабочую раскладку
        else:
            self.data, self.error = data, ""

    def poll(self, interval=0.4):
        now = time.monotonic()
        if now < self._next:
            return
        self._next = now + interval
        try:
            if os.path.getmtime(self.path) != self._mtime:
                self.reload()
        except OSError:
            pass

    def screen(self, name):
        return self.data.get("screens", {}).get(name)

    def draw(self, g, ui, name):
        """Рисует экран. True — экран нарисован (для replace-экранов стандартный пропускают)."""
        scr = self.screen(name)
        if not scr or not scr.get("enabled", True):
            return False
        W, H = g.width, g.height
        u = ui_scale(W, H)
        for el in scr.get("elements", []):
            try:
                self._draw_element(ui, el, W, H, u)
            except Exception as e:                   # один плохой элемент не ломает кадр
                self.error = f"{el.get('id', '?')}: {e}"
        return True

    @staticmethod
    def _draw_element(ui, el, W, H, u):
        kind = el.get("type")
        col = clean_color(el.get("color"), (255, 255, 255, 255))
        if kind == "text":
            cx, cy = text_pos(el, W, H, u)
            ax = el.get("align", "center")
            from .protocol import VERSION
            ui.text(str(el.get("text", "")).replace("{version}", str(VERSION)), cx, H - cy, font_px(el.get("size", 12), u), col,
                    ax if ax in ("left", "center", "right") else "center", "center",
                    bold=bool(el.get("bold")), shadow=bool(el.get("shadow")))
            return
        left, top, w, h = resolve(el, W, H, u)
        bottom = H - (top + h)                       # в игре ось y направлена вверх
        if kind == "rect":
            ui.rect(left, bottom, w, h, col, clean_color(el.get("color2")))
            # color — нижний цвет градиента, color2 — верхний
        elif kind == "panel":
            from .hud import panel
            panel(ui, left, bottom, w, h)
        elif kind == "image":
            ui.image(el.get("texture", ""), left, bottom, w, h, col)
        elif kind == "button":
            ui.button(el.get("action") or el.get("id", "btn"), left, bottom, w, h,
                      el.get("text", ""), font_px(el.get("size", 12), u),
                      texture=el.get("texture", "auto"), color=col)
