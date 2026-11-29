"""Стандартные раскладки ВСЕХ экранов Acrylic.

Этот модуль не зависит от pyglet/moderngl: им пользуются и игра (если в layouts/ui.json нет нужной сцены),
и редактор (кнопка «Сбросить сцену»). Координаты — в опорном разрешении 1280×720, y сверху.
Для anchor="c" (x, y) — смещение ЦЕНТРА виджета от центра экрана; для остальных якорей — смещение
соответствующего угла/края (как в Unity RectTransform)."""
import copy

DW, DH = 1280, 720

TEXT = [255, 245, 232, 255]
TEXT2 = [218, 190, 160, 255]
TEXT3 = [183, 155, 130, 255]
ERR = [255, 125, 105, 255]

# Сцена -> (название в редакторе, к какому «фону» относится)
SCENES = {
    "menu": "Главное меню",
    "worlds": "Одиночная игра (выбор мира)",
    "create_world": "Создание мира",
    "multi": "Сетевая игра",
    "connecting": "Подключение",
    "settings": "Настройки",
    "pause": "Пауза",
    "inv": "Инвентарь",
    "play": "Игра (HUD)",
    "chat": "Чат",
    "console": "Консоль",
}
MENU_BG = ("menu", "worlds", "create_world", "multi", "connecting")   # на фоне панорама, остальное — мир

# Допустимые значения (используются редактором для выпадающих списков)
TYPES = ("button", "label", "image", "panel", "rect", "field", "input", "list", "grid", "hotbar", "health",
         "crosshair", "progress", "log", "itemname", "hudlines", "skinpreview")
GRID_SOURCES = ("creative", "tabs", "bag", "hotbar_slots", "recipes")
LIST_SOURCES = ("servers", "worlds")
LOG_SOURCES = ("console", "chat", "recent")
BINDS = ("mp.nick", "mp.ip", "mp.port", "cfg.nick", "world.name", "world.seed", "chat", "console")
PROGRESS_BINDS = ("mining", "mods")
FIT_MODES = ("stretch", "contain", "cover")
MODES = ("", "survival", "creative")
ACTIONS = ("", "singleplayer", "multiplayer", "settings", "quit", "resume", "inventory", "console", "leave", "back",
           "choose_skin", "world_new", "world_back", "world_cancel", "world_create", "mp_back", "mp_connect",
           "mp_refresh", "mp_cancel", "world_type:beautiful", "world_type:normal", "world_type:flat",
           "set:rd:-1", "set:rd:1", "set:sens:-1", "set:sens:1", "set:fov:-1", "set:fov:1",
           "set:volume:-1", "set:volume:1", "set:particles:0", "set:bob:0",
           "craft:planks", "craft:brick", "craft:door", "craft:bed")
PLACEHOLDERS = ("nick", "rd", "sens", "fov", "volume", "particles", "bob", "skin", "version", "fps", "mp_error",
                "mp_hint", "lan_status", "conn_text", "conn_status", "world_error", "world_scroll_info",
                "item_name", "item_desc", "inv_hint", "server_name", "ping", "gamemode", "world_name")


class Scene:
    """Сборщик виджетов относительно панели (координаты child — от левого/верхнего угла панели)."""

    def __init__(self, cx=0, cy=0, pw=0, ph=0):
        self.cx, self.cy, self.pw, self.ph = cx, cy, pw, ph
        self.items = []
        self._n = {}

    def uid(self, base):
        self._n[base] = self._n.get(base, 0) + 1
        return base if self._n[base] == 1 else "%s_%d" % (base, self._n[base])

    def add(self, type_, id_, left, top, w, h, **kw):
        """left/top — от верхнего левого угла панели (или экрана, если панели нет)."""
        x = self.cx + left + w / 2 - self.pw / 2
        y = self.cy + top + h / 2 - self.ph / 2
        wd = {"id": self.uid(id_), "type": type_, "x": round(x), "y": round(y), "w": round(w), "h": round(h),
              "anchor": "c", "visible": True}
        wd.update(kw)
        self.items.append(wd)
        return wd

    def raw(self, type_, id_, **kw):
        wd = {"id": self.uid(id_), "type": type_, "anchor": "c", "x": 0, "y": 0, "w": 100, "h": 40, "visible": True}
        wd.update(kw)
        self.items.append(wd)
        return wd


def _dim(s, a0, a1=None, color=None):
    c = color or [0, 0, 0, a0]
    kw = dict(stretch=True, color=c)
    if a1 is not None:
        kw["color2"] = [c[0], c[1], c[2], a1]
    s.raw("rect", "dim", **kw)


def _title(s, y=115):
    s.raw("label", "title_shadow", x=3, y=y + 3, w=600, h=70, text="ACRYLIC", size=60, color=[0, 0, 0, 255], bold=True, align="center")
    s.raw("label", "title", x=0, y=y, w=600, h=70, text="ACRYLIC", size=60, color=TEXT, bold=True, align="center")


def _panel(s, cy, w, h, name="panel"):
    s.cy, s.cx, s.pw, s.ph = DH / 2 * 0 + cy, 0, w, h
    s.raw("panel", name, x=0, y=round(cy), w=w, h=h)


def _strip(s, w):
    s.add("rect", "strip", 2, 2, w - 4, 5, color=[199, 133, 77, 255])


# ---------------------------------------------------------------- экраны вне игры
def scene_menu():
    s = Scene()
    _dim(s, 100, 175)
    _title(s, -187)
    s.raw("rect", "title_line", x=0, y=-152, w=300, h=2, color=[196, 154, 108, 255])
    s.raw("label", "subtitle", x=0, y=-140, w=600, h=20, text="воксельная песочница · игра по сети", size=11, color=TEXT2, align="center")
    s.raw("panel", "main_panel", x=0, y=72, w=376, h=290)
    for i, (act, text) in enumerate((("singleplayer", "Одиночная игра"), ("multiplayer", "Сетевая игра"),
                                     ("settings", "Настройки"), ("quit", "Выйти из игры"))):
        s.raw("button", "btn_" + act, x=0, y=-21 + i * 62, w=320, h=48, text=text, size=12, action=act, skin="auto")
    s.raw("label", "version", anchor="bl", x=14, y=-8, w=200, h=14, text="Acrylic {version}", size=9, color=TEXT2, align="left")
    return s.items


def scene_worlds():
    s = Scene()
    _dim(s, 150, 205)
    _title(s, 115)
    _panel(s, 18, 680, 500)
    s.add("label", "caption", 0, 22, 680, 32, text="Выбор мира", size=18, bold=True, color=TEXT, align="center")
    s.add("list", "world_list", 28, 54, 624, 322, source="worlds", row_h=58, gap=8, size=10,
          empty_text="Сохранённых миров пока нет")
    s.add("label", "world_error", 28, 396, 624, 18, text="{world_error}", size=9, color=ERR, align="center")
    s.add("label", "scroll_info", 28, 410, 624, 18, text="{world_scroll_info}", size=9, color=TEXT2, align="center")
    s.add("button", "btn_new", 28, 426, 300, 46, text="Создать новый мир", size=11, action="world_new", skin="auto")
    s.add("button", "btn_back", 492, 426, 160, 46, text="Назад", size=11, action="world_back", skin="auto")
    return s.items


def scene_create_world():
    s = Scene()
    _dim(s, 155, 210)
    _title(s, 115)
    _panel(s, 12, 620, 500)
    s.add("label", "caption", 0, 26, 620, 32, text="Создание мира", size=18, bold=True, color=TEXT, align="center")
    s.add("label", "lbl_name", 34, 84, 552, 16, text="Название мира", size=10, color=TEXT2, align="left")
    s.add("field", "fld_name", 34, 110, 552, 36, bind="world.name", hint="Например: Мой мир")
    s.add("label", "lbl_seed", 34, 168, 552, 16, text="Seed (оставь пустым для случайного)", size=10, color=TEXT2, align="left")
    s.add("field", "fld_seed", 34, 188, 552, 34, bind="world.seed", hint="Случайный seed")
    s.add("label", "lbl_type", 34, 248, 552, 16, text="Тип мира", size=10, color=TEXT2, align="left")
    bw = (552 - 16) / 3
    for i, (ident, label, hint) in enumerate((("beautiful", "Красивый", "Равнины, озёра, рощи и пещеры"),
                                              ("normal", "Обычный", "Классический спокойный ландшафт"),
                                              ("flat", "Плоский", "Ровная площадка для строительства"))):
        s.add("button", "type_" + ident, 34 + i * (bw + 8), 320, bw, 50, text=label, size=10,
              action="world_type:" + ident, skin="auto", active="world_type=" + ident)
        s.add("label", "hint_" + ident, 34 + i * (bw + 8), 376, bw, 24, text=hint, size=8, color=TEXT2, align="center")
    s.add("label", "world_error", 34, 402, 552, 18, text="{world_error}", size=9, color=ERR, align="center")
    s.add("button", "btn_create", 34, 424, 330, 48, text="Создать и играть", size=12, action="world_create", skin="auto")
    s.add("button", "btn_cancel", 426, 424, 160, 48, text="Отмена", size=11, action="world_cancel", skin="auto")
    return s.items


def scene_multi():
    s = Scene()
    _dim(s, 175)
    _panel(s, 0, 720, 580)
    s.add("label", "caption", 28, 20, 500, 30, text="Сетевая игра", size=18, bold=True, color=TEXT, align="left")
    s.add("label", "subcaption", 28, 54, 660, 16, text="Укажите ник, IP и порт — или выберите сервер из найденных в вашей сети", size=9, color=TEXT2, align="left")
    x = 28
    for name, label, w, hint in (("nick", "Ник", 200, "Player"), ("ip", "IP-адрес", 316, "192.168.0.10"), ("port", "Порт", 120, "25565")):
        s.add("label", "lbl_" + name, x, 76, w, 14, text=label, size=9, color=TEXT2, align="left")
        s.add("field", "fld_" + name, x, 94, w, 34, bind="mp." + name, hint=hint)
        x += w + 14
    s.add("label", "lan_caption", 28, 146, 340, 18, text="Серверы в локальной сети", size=11, bold=True, color=TEXT, align="left")
    s.add("label", "lan_status", 368, 148, 200, 16, text="{lan_status}", size=9, color=TEXT2, align="right")
    s.add("button", "btn_refresh", 582, 143, 110, 28, text="Обновить", size=10, action="mp_refresh", skin="auto")
    s.add("list", "server_list", 28, 180, 664, 246, source="servers", row_h=54, gap=6, size=11,
          empty_text="Серверы не найдены",
          empty_hint="Запустите server.py в этой сети или введите адрес вручную")
    s.add("label", "mp_error", 28, 440, 664, 16, text="{mp_error}", size=10, color=ERR, align="left", show_if="mp_error")
    s.add("label", "mp_hint", 28, 440, 664, 16, text="Двойной клик по серверу — быстрое подключение · Tab — следующее поле",
          size=9, color=TEXT2, align="left", show_if="!mp_error")
    s.add("button", "btn_connect", 28, 508, 320, 46, text="Подключиться", size=12, action="mp_connect", skin="auto")
    s.add("button", "btn_back", 532, 508, 160, 46, text="Назад", size=12, action="mp_back", skin="auto")
    return s.items


def scene_connecting():
    s = Scene()
    _dim(s, 190)
    _panel(s, 0, 440, 250)
    s.add("label", "caption", 0, 26, 440, 32, text="Подключение", size=18, bold=True, color=TEXT, align="center")
    s.add("label", "conn_text", 20, 62, 400, 20, text="{conn_text}", size=11, color=TEXT, align="center")
    s.add("label", "conn_status", 20, 94, 400, 20, text="{conn_status}", size=10, color=TEXT2, align="center")
    s.add("progress", "mods_bar", 40, 150, 360, 8, bind="mods")
    s.add("button", "btn_cancel", 110, 180, 220, 44, text="Отмена", size=12, action="mp_cancel", skin="auto")
    return s.items


# ---------------------------------------------------------------- пауза / настройки / инвентарь
def _pause_frame(s, title, sub):
    _dim(s, 178, color=[8, 9, 12, 178])
    _panel(s, 0, 520, 610)
    _strip(s, 520)
    s.add("label", "caption", 0, 22, 520, 44, text=title, size=21, bold=True, color=[255, 241, 220, 255], align="center")
    s.add("label", "subcaption", 0, 66, 520, 14, text=sub, size=8, color=[191, 154, 119, 255], align="center")


def scene_pause():
    s = Scene()
    _pause_frame(s, "ПАУЗА", "ACRYLIC  /  МИР НА ПАУЗЕ")
    for n, (act, label) in enumerate((("resume", "Продолжить"), ("inventory", "Инвентарь и создание"),
                                      ("settings", "Настройки"), ("console", "Командная консоль"),
                                      ("leave", "Сохранить и выйти в меню"), ("quit", "Закрыть Acrylic"))):
        s.add("button", "btn_" + act, 50, 128 + n * 52, 420, 42, text=label, size=11, action=act, skin="auto", accent=(n == 0))
    s.add("label", "esc_hint", 0, 626, 520, 16, text="ESC - вернуться в игру", size=8, color=[194, 166, 139, 255], align="center")
    return s.items


def scene_settings():
    s = Scene()
    _pause_frame(s, "НАСТРОЙКИ", "ACRYLIC  /  ПРОФИЛЬ И ПАРАМЕТРЫ")
    s.add("label", "sec_profile", 50, 128, 420, 42, text="ПРОФИЛЬ И ВИД", size=9, bold=True, color=[255, 220, 180, 255], align="left")
    s.add("label", "lbl_nick", 50, 176, 100, 42, text="Ник игрока", size=9, color=[244, 226, 204, 255], align="left")
    s.add("field", "fld_nick", 162, 176, 180, 42, bind="cfg.nick", hint="Player")
    s.add("button", "btn_skin", 352, 176, 160, 42, text="Выбрать скин", size=8, action="choose_skin", skin="auto")
    s.add("label", "skin_name", 50, 230, 420, 42, text="Текущий скин: {skin}", size=7, color=[190, 163, 137, 255], align="left")
    top = 279
    for key, label in (("rd", "Дальность прорисовки"), ("sens", "Чувствительность"), ("fov", "Поле зрения"), ("volume", "Громкость")):
        s.add("label", "lbl_" + key, 50, top, 260, 42, text=label, size=9, color=[244, 226, 204, 255], align="left")
        s.add("button", "minus_" + key, 324, top, 38, 42, text="−", size=14, action="set:%s:-1" % key, skin="auto")
        s.add("label", "val_" + key, 343, top, 80, 42, text="{%s}" % key, size=9, color=[255, 241, 220, 255], align="center")
        s.add("button", "plus_" + key, 432, top, 38, 42, text="+", size=14, action="set:%s:1" % key, skin="auto")
        top += 48
    s.add("button", "btn_particles", 50, 471, 165, 42, text="Частицы: {particles}", size=8, action="set:particles:0", skin="auto")
    s.add("button", "btn_bob", 225, 471, 175, 42, text="Покачивание: {bob}", size=8, action="set:bob:0", skin="auto")
    s.add("button", "btn_back", 50, 521, 420, 42, text="Назад", size=10, action="back", skin="auto")
    s.add("label", "esc_hint", 0, 626, 520, 16, text="ESC - вернуться в игру", size=8, color=[194, 166, 139, 255], align="center")
    return s.items


def scene_inv():
    s = Scene()
    _dim(s, 178, color=[7, 8, 10, 178])
    _panel(s, 0, 920, 590)
    _strip(s, 920)
    s.add("label", "caption_creative", 24, 18, 400, 36, text="АРСЕНАЛ", size=18, bold=True, color=[255, 241, 220, 255], align="left", mode="creative")
    s.add("label", "caption_survival", 24, 18, 400, 36, text="РЮКЗАК", size=18, bold=True, color=[255, 241, 220, 255], align="left", mode="survival")
    s.add("label", "subcaption", 25, 50, 500, 16, text="Acrylic  /  блоки, снаряжение и ремесло", size=7, color=[187, 153, 122, 255], align="left")
    s.add("skinpreview", "preview", 660, 115, 230, 300)
    s.add("label", "lbl_preview", 660, 91, 230, 16, text="ПЕРСОНАЖ", size=8, bold=True, color=[222, 183, 140, 255], align="center")
    s.add("label", "skin_name", 660, 421, 230, 16, text="Скин: {skin}", size=7, color=TEXT3, align="center")
    # творческий режим
    s.add("grid", "tabs", 24, 74, 353, 38, source="tabs", cell=38, gap=7, cols=8, mode="creative")
    s.add("grid", "items", 24, 176, 386, 239, source="creative", cell=43, gap=6, cols=8, mode="creative")
    s.add("label", "item_name", 24, 398, 520, 20, text="{item_name}", size=10, bold=True, color=[255, 241, 220, 255], align="left", mode="creative")
    s.add("label", "item_desc", 24, 417, 520, 18, text="{item_desc}", size=7, color=[188, 159, 133, 255], align="left", mode="creative")
    # выживание
    s.add("label", "lbl_bag", 24, 138, 300, 16, text="СУМКИ", size=8, bold=True, color=[224, 184, 140, 255], align="left", mode="survival")
    s.add("grid", "bag", 24, 166, 400, 130, source="bag", cell=40, gap=5, cols=9, mode="survival")
    s.add("label", "lbl_craft", 24, 297, 300, 16, text="МАСТЕРСКАЯ", size=8, bold=True, color=[224, 184, 140, 255], align="left", mode="survival")
    s.add("grid", "recipes", 24, 310, 428, 95, source="recipes", cell=210, cell_h=44, gap=8, cols=2, mode="survival")
    # панель быстрого доступа
    s.add("label", "lbl_hotbar", 24, 486, 400, 16, text="ПАНЕЛЬ БЫСТРОГО ДОСТУПА", size=8, bold=True, color=[224, 184, 140, 255], align="left")
    s.add("grid", "hotbar_slots", 24, 505, 435, 43, source="hotbar_slots", cell=43, gap=6, cols=9)
    s.add("label", "inv_hint", 24, 470, 600, 16, text="{inv_hint}", size=7, color=TEXT3, align="left")
    s.add("label", "close_hint", 698, 564, 200, 16, text="E / Esc - закрыть", size=8, color=TEXT3, align="right")
    return s.items


# ---------------------------------------------------------------- HUD / чат / консоль
def scene_play():
    s = Scene()
    s.raw("crosshair", "crosshair", x=0, y=0, w=18, h=18)
    s.raw("progress", "mining", x=0, y=21, w=88, h=7, bind="mining")
    s.raw("health", "health", anchor="b", x=0, y=-79, w=178, h=9, mode="survival")
    s.raw("hotbar", "hotbar", anchor="b", x=0, y=-16, w=498, h=50)
    s.raw("itemname", "itemname", anchor="b", x=0, y=-82, w=300, h=40)
    s.raw("hudlines", "debug_lines", anchor="tl", x=12, y=4, w=520, h=110, states=["play", "chat"])
    s.raw("log", "recent_log", anchor="bl", x=14, y=-104, w=620, h=102, source="recent", rows=6, states=["play"])
    return s.items


def scene_chat():
    s = Scene()
    s.cx, s.cy, s.pw, s.ph = 0, 0, 0, 0
    L, B, PW, PH = 18, 18, 760, 232

    def bl(type_, id_, left, bottom, w, h, **kw):
        wd = {"id": s.uid(id_), "type": type_, "anchor": "bl", "x": L + left, "y": -(B + bottom), "w": w, "h": h, "visible": True}
        wd.update(kw)
        s.items.append(wd)

    bl("panel", "panel", 0, 0, PW, PH)
    bl("label", "caption", 12, PH - 24, 200, 16, text="ЧАТ МИРА", size=9, bold=True, color=[230, 190, 145, 255], align="left")
    bl("label", "hint_top", PW - 312, PH - 24, 300, 16, text="↑↓ история   PgUp/PgDn прокрутка", size=7, color=[178, 150, 126, 255], align="right")
    bl("input", "chat_input", 9, 8, PW - 18, 32, bind="chat")
    bl("log", "chat_log", 12, 46, PW - 24, 160, source="chat", rows=8)
    bl("label", "hint_bottom", PW - 400, -18, 400, 14, text="Enter - отправить    Esc - закрыть    /команда - выполнить команду", size=7, color=[202, 174, 145, 255], align="right")
    return s.items


def scene_console():
    s = Scene()
    L, T, PW, PH = 16, 16, 1000, 440

    def tl(type_, id_, left, top, w, h, **kw):
        wd = {"id": s.uid(id_), "type": type_, "anchor": "tl", "x": L + left, "y": T + top, "w": w, "h": h, "visible": True}
        wd.update(kw)
        s.items.append(wd)

    tl("panel", "panel", 0, 0, PW, PH)
    tl("label", "caption", 14, 8, 300, 20, text="Консоль", size=12, bold=True, color=TEXT, align="left")
    tl("label", "hint", PW - 614, 8, 600, 20, text="help — команды · ↑↓ история · PgUp/PgDn прокрутка · Esc/` закрыть", size=9, color=TEXT2, align="right")
    tl("log", "console_log", 10, 40, PW - 20, 356, source="console", rows=21)
    tl("input", "console_input", 10, 404, PW - 20, 26, bind="console")
    return s.items


BUILDERS = {
    "menu": scene_menu, "worlds": scene_worlds, "create_world": scene_create_world, "multi": scene_multi,
    "connecting": scene_connecting, "settings": scene_settings, "pause": scene_pause, "inv": scene_inv,
    "play": scene_play, "chat": scene_chat, "console": scene_console,
}


def default_scene(name):
    """Свежая копия стандартной сцены: {'replace': True, 'widgets': [...]}."""
    return {"replace": True, "widgets": copy.deepcopy(BUILDERS[name]())}


def default_layout():
    return {"version": 2, "settings": {}, "scenes": {n: default_scene(n) for n in SCENES}}
