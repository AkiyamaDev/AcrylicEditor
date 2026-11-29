
import time

from . import hud
from .hud import panel, scale
from .protocol import DEFAULT_PORT, PROTOCOL, VERSION


VISIBLE_ROWS = 4

TEXT = (255, 245, 232, 255)
TEXT_SECONDARY = (218, 190, 160, 255)
TEXT_MUTED = (174, 146, 121, 255)
ERROR_COLOR = (255, 125, 105, 255)

WOOD_DARK = (42, 27, 19, 245)
WOOD_PANEL = (56, 37, 26, 245)
WOOD_BORDER = (139, 96, 64, 255)
WOOD_BORDER_LIGHT = (196, 154, 108, 255)


def draw(g, ui):
    """Выбирает экран в зависимости от текущего состояния."""
    if g.state == "menu":
        draw_menu(g, ui)
    elif g.state == "multi":
        draw_multi(g, ui)
    else:
        draw_connecting(g, ui)


# --------------------------------------------------
# Заголовок
# --------------------------------------------------

def _title(g, ui, u, y):
    W = g.width
    size = max(30, int(60 * u))

    ui.text(
        "ACRYLIC",
        W / 2 + 3,
        y - 3,
        size,
        (0, 0, 0, 255),
        "center",
        "center",
        bold=True
    )

    ui.text(
        "ACRYLIC",
        W / 2,
        y,
        size,
        TEXT,
        "center",
        "center",
        bold=True
    )

    lw = 300 * u
    ly = y - size * 0.72

    ui.rect(
        W / 2 - lw / 2,
        ly,
        lw,
        2,
        WOOD_BORDER_LIGHT
    )

    ui.text(
        "воксельная песочница · игра по сети",
        W / 2,
        ly - 18 * u,
        11,
        TEXT_SECONDARY,
        "center"
    )


# --------------------------------------------------
# Главное меню
# --------------------------------------------------

def draw_menu(g, ui):
    W, H, u = g.width, g.height, scale(g)

    if g.menu_page == "settings":
        hud.draw_pause(g, ui)
        return
    if g.menu_page == "worlds":
        draw_worlds(g, ui)
        return
    if g.menu_page == "create_world":
        draw_create_world(g, ui)
        return

    ui.rect(
        0, 0, W, H,
        (0, 0, 0, 100),
        (0, 0, 0, 175)
    )

    _title(g, ui, u, H * 0.76)

    items = (
        ("singleplayer", "Одиночная игра"),
        ("multiplayer", "Сетевая игра"),
        ("settings", "Настройки"),
        ("quit", "Выйти из игры")
    )

    bw = 320 * u
    bh = 48 * u
    gap = 14 * u

    total = len(items) * bh + (len(items) - 1) * gap

    pw = bw + 56 * u
    ph = total + 56 * u

    px = (W - pw) / 2
    py = H * 0.40 - ph / 2

    panel(ui, px, py, pw, ph)

    y = py + ph - 28 * u - bh

    for ident, label in items:
        ui.button(
            ident,
            px + 28 * u,
            y,
            bw,
            bh,
            label,
            12
        )

        y -= bh + gap

    ui.text(
        f"Acrylic {VERSION}",
        14,
        12,
        9,
        TEXT_SECONDARY
    )


# --------------------------------------------------
# Сетевая игра
# --------------------------------------------------

def draw_multi(g, ui):
    W, H, u = g.width, g.height, scale(g)

    mx, my = ui.mouse

    ui.rect(
        0, 0, W, H,
        (0, 0, 0, 175)
    )

    pw = 720 * u
    ph = 580 * u

    px = (W - pw) / 2
    py = (H - ph) / 2

    panel(ui, px, py, pw, ph)

    ui.text(
        "Сетевая игра",
        px + 28 * u,
        py + ph - 44 * u,
        18,
        TEXT,
        bold=True
    )

    ui.text(
        "Укажите ник, IP и порт — или выберите сервер из найденных в вашей сети",
        px + 28 * u,
        py + ph - 66 * u,
        9,
        TEXT_SECONDARY
    )

    fy = py + ph - 128 * u
    fh = 34 * u

    x = px + 28 * u

    fields = (
        ("nick", "Ник", 200, "Player"),
        ("ip", "IP-адрес", 316, "192.168.0.10"),
        ("port", "Порт", 120, str(DEFAULT_PORT))
    )

    for name, label, w, hint in fields:
        ui.text(
            label,
            x,
            fy + fh + 7 * u,
            9,
            TEXT_SECONDARY
        )

        ui.field(
            ("field", name),
            x,
            fy,
            w * u,
            fh,
            g.mp[name],
            g.mp_focus == name,
            hint
        )

        x += (w + 14) * u

    hy = fy - 34 * u

    ui.text(
        "Серверы в локальной сети",
        px + 28 * u,
        hy,
        11,
        TEXT,
        bold=True
    )

    status = g.lan.error or (
        "поиск" + "." * (int(time.time() * 2) % 4)
    )

    ui.text(
        status,
        px + pw - 28 * u - 124 * u,
        hy,
        9,
        TEXT_SECONDARY,
        "right"
    )

    ui.button(
        "mp_refresh",
        px + pw - 28 * u - 110 * u,
        hy - 9 * u,
        110 * u,
        28 * u,
        "Обновить",
        10
    )

    lx = px + 28 * u
    lw = pw - 56 * u

    rh = 54 * u
    gap = 6 * u

    box_h = (
        VISIBLE_ROWS * rh
        + (VISIBLE_ROWS - 1) * gap
        + 12 * u
    )

    box_y = hy - 18 * u - box_h

    ui.rect(
        lx, box_y,
        lw, box_h,
        WOOD_DARK
    )

    ui.border(
        lx, box_y,
        lw, box_h,
        2,
        WOOD_BORDER
    )

    servers = g.lan.list()
    n = len(servers)

    g.srv_scroll = max(
        0,
        min(
            g.srv_scroll,
            max(0, n - VISIBLE_ROWS)
        )
    )

    if n == 0:
        cy = box_y + box_h / 2

        ui.text(
            "Серверы не найдены",
            lx + lw / 2,
            cy + 12 * u,
            12,
            TEXT,
            "center",
            "center",
            bold=True
        )

        ui.text(
            "Запустите server.py в этой сети или введите адрес вручную",
            lx + lw / 2,
            cy - 12 * u,
            9,
            TEXT_SECONDARY,
            "center",
            "center"
        )

    for i in range(VISIBLE_ROWS):
        idx = g.srv_scroll + i

        if idx >= n:
            break

        s = servers[idx]

        ry = (
            box_y + box_h - 6 * u
            - (i + 1) * rh
            - i * gap
        )

        rx = lx + 6 * u
        rw = lw - 12 * u

        sel = g.mp_sel == s["sid"]

        hov = (
            rx <= mx <= rx + rw
            and ry <= my <= ry + rh
        )

        bg = (
            (105, 72, 49, 230)
            if sel
            else (76, 49, 33, 220)
            if hov
            else (42, 27, 19, 220)
        )

        border_color = (
            WOOD_BORDER_LIGHT
            if sel or hov
            else WOOD_BORDER
        )

        ui.rect(
            rx, ry,
            rw, rh,
            bg
        )

        ui.border(
            rx, ry,
            rw, rh,
            1,
            border_color
        )

        ok = s["proto"] == PROTOCOL

        ui.rect(
            rx + 12 * u,
            ry + rh - 25 * u,
            8 * u,
            8 * u,
            (100, 220, 125, 255)
            if ok
            else (255, 115, 95, 255)
        )

        ui.text(
            s["name"],
            rx + 30 * u,
            ry + rh - 25 * u,
            11,
            TEXT,
            bold=True
        )

        ui.text(
            s["motd"]
            if ok
            else "другая версия протокола",
            rx + 30 * u,
            ry + 11 * u,
            9,
            TEXT_SECONDARY
            if ok
            else ERROR_COLOR
        )

        ui.text(
            f"{s['players']}/{s['max']}",
            rx + rw - 14 * u,
            ry + rh - 25 * u,
            11,
            TEXT,
            "right"
        )

        ui.text(
            f"{s['ip']}:{s['port']}",
            rx + rw - 14 * u,
            ry + 11 * u,
            9,
            TEXT_SECONDARY,
            "right"
        )

        ui.areas.append(
            (("srv", idx), rx, ry, rw, rh)
        )

    if n > VISIBLE_ROWS:
        th = box_h * VISIBLE_ROWS / n

        ty = (
            box_y + box_h - th
            - (box_h - th)
            * g.srv_scroll
            / (n - VISIBLE_ROWS)
        )

        ui.rect(
            lx + lw - 5 * u,
            ty,
            3 * u,
            th,
            WOOD_BORDER_LIGHT
        )

    if g.mp_error:
        ui.text(
            g.mp_error,
            px + 28 * u,
            box_y - 24 * u,
            10,
            ERROR_COLOR
        )
    else:
        ui.text(
            "Двойной клик по серверу — быстрое подключение · Tab — следующее поле",
            px + 28 * u,
            box_y - 24 * u,
            9,
            TEXT_SECONDARY
        )

    ui.button(
        "mp_connect",
        px + 28 * u,
        py + 26 * u,
        320 * u,
        46 * u,
        "Подключиться",
        12
    )

    ui.button(
        "mp_back",
        px + pw - 28 * u - 160 * u,
        py + 26 * u,
        160 * u,
        46 * u,
        "Назад",
        12
    )


# --------------------------------------------------
# Подключение
# --------------------------------------------------

def draw_connecting(g, ui):
    W, H, u = g.width, g.height, scale(g)

    ui.rect(
        0, 0, W, H,
        (0, 0, 0, 190)
    )

    pw = 440 * u
    ph = 250 * u

    px = (W - pw) / 2
    py = (H - ph) / 2

    panel(ui, px, py, pw, ph)

    ui.text(
        "Подключение",
        W / 2,
        py + ph - 48 * u,
        18,
        TEXT,
        "center",
        bold=True
    )

    ui.text(
        g.conn_text,
        W / 2,
        py + ph - 76 * u,
        11,
        TEXT,
        "center"
    )

    ui.text(
        g.conn_status + "." * (int(time.time() * 2) % 4),
        W / 2,
        py + ph - 108 * u,
        10,
        TEXT_SECONDARY,
        "center"
    )

    if g.mods_total > 0:
        frac = min(
            1.0,
            g.mods_got / g.mods_total
        )

        bw = pw - 80 * u

        ui.rect(
            px + 40 * u,
            py + 92 * u,
            bw,
            8 * u,
            (42, 27, 19, 255)
        )

        ui.border(
            px + 40 * u,
            py + 92 * u,
            bw,
            8 * u,
            1,
            WOOD_BORDER
        )

        ui.rect(
            px + 40 * u,
            py + 92 * u,
            bw * frac,
            8 * u,
            WOOD_BORDER_LIGHT
        )

    ui.button(
        "mp_cancel",
        W / 2 - 110 * u,
        py + 26 * u,
        220 * u,
        44 * u,
        "Отмена",
        12
    )


# --------------------------------------------------
# Выбор и создание одиночных миров
# --------------------------------------------------

def draw_worlds(g, ui):
    W, H, u = g.width, g.height, scale(g)
    ui.rect(0, 0, W, H, (0, 0, 0, 150), (0, 0, 0, 205))
    _title(g, ui, u, H * 0.84)
    pw, ph = 680 * u, 500 * u
    px, py = (W - pw) / 2, (H - ph) / 2 - 18 * u
    panel(ui, px, py, pw, ph)
    ui.text("Выбор мира", W / 2, py + ph - 38 * u, 18, TEXT, "center", bold=True)
    worlds = g.world_entries
    row_h, gap = 58 * u, 8 * u
    visible = 5
    g.world_scroll = max(0, min(g.world_scroll, max(0, len(worlds) - visible)))
    start_y = py + ph - 112 * u
    if not worlds:
        ui.text("Сохранённых миров пока нет", W / 2, start_y - 36 * u, 13, TEXT_SECONDARY, "center")
    if g.world_error:
        ui.text(g.world_error, W / 2, py + 86 * u, 9, ERROR_COLOR, "center", width=int(pw - 50 * u))
    for row in range(visible):
        index = g.world_scroll + row
        if index >= len(worlds):
            break
        item = worlds[index]
        y = start_y - row * (row_h + gap)
        label = f"{item['name']}   ·   {item['type']}   ·   seed {item['seed']}"
        ui.button(("world", item["id"]), px + 28 * u, y, pw - 56 * u, row_h, label, 10)
    ui.button("world_new", px + 28 * u, py + 28 * u, 300 * u, 46 * u, "Создать новый мир", 11)
    ui.button("world_back", px + pw - 188 * u, py + 28 * u, 160 * u, 46 * u, "Назад", 11)
    if len(worlds) > visible:
        ui.text(f"{g.world_scroll + 1}-{min(len(worlds), g.world_scroll + visible)} из {len(worlds)} · колесо мыши для прокрутки",
                W / 2, py + 88 * u, 9, TEXT_SECONDARY, "center")

def draw_create_world(g, ui):
    W, H, u = g.width, g.height, scale(g)
    ui.rect(0, 0, W, H, (0, 0, 0, 155), (0, 0, 0, 210))
    _title(g, ui, u, H * 0.84)
    pw, ph = 620 * u, 500 * u
    px, py = (W - pw) / 2, (H - ph) / 2 - 12 * u
    panel(ui, px, py, pw, ph)
    ui.text("Создание мира", W / 2, py + ph - 42 * u, 18, TEXT, "center", bold=True)
    left, fw = px + 34 * u, pw - 68 * u
    ui.text("Название мира", left, py + ph - 100 * u, 10, TEXT_SECONDARY)
    ui.field(("world_field", "name"), left, py + ph - 146 * u, fw, 36 * u,
             g.world_form["name"], g.world_focus == "name", "Например: Мой мир")
    ui.text("Seed (оставь пустым для случайного)", left, py + ph - 180 * u, 10, TEXT_SECONDARY)
    ui.field(("world_field", "seed"), left, py + ph - 222 * u, fw, 34 * u,
             g.world_form["seed"], g.world_focus == "seed", "Случайный seed")
    ui.text("Тип мира", left, py + ph - 260 * u, 10, TEXT_SECONDARY)
    options = (("beautiful", "Красивый", "Равнины, озёра, рощи и пещеры"),
               ("normal", "Обычный", "Классический спокойный ландшафт"),
               ("flat", "Плоский", "Ровная площадка для строительства"))
    bw = (fw - 16 * u) / 3
    for i, (ident, label, hint) in enumerate(options):
        bx = left + i * (bw + 8 * u)
        selected = g.world_type == ident
        ui.button(("world_type", ident), bx, py + 130 * u, bw, 50 * u, label, 10, accent=selected)
        ui.text(hint, bx + bw / 2, py + 112 * u, 8, TEXT_SECONDARY, "center", width=int(bw))
        if selected:
            ui.border(bx, py + 130 * u, bw, 50 * u, 3, WOOD_BORDER_LIGHT)
    ui.button("world_create", left, py + 28 * u, 330 * u, 48 * u, "Создать и играть", 12)
    ui.button("world_cancel", px + pw - 194 * u, py + 28 * u, 160 * u, 48 * u, "Отмена", 11)
    if g.world_error:
        ui.text(g.world_error, W / 2, py + 90 * u, 9, ERROR_COLOR, "center")
