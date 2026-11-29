
"""Acrylic HUD, pause, inventory and console."""
import math
import time

from .blocks import (
    NAMES, DESC, CATEGORIES, ITEMS,
    EMIT_LVL, EMIT_CID, PALETTE, TORCH
)

from .ui import (
    ACCENT,
    WOOD_DARK,
    WOOD_PANEL,
    WOOD_PANEL_LIGHT,
    WOOD_BORDER,
    WOOD_BORDER_LIGHT
)


PANEL0 = (42, 27, 19, 245)
PANEL1 = (56, 37, 26, 245)

LEVEL_COL = {
    "DEBUG": (190, 165, 140),
    "INFO": (255, 245, 232),
    "WARNING": (255, 210, 120),
    "ERROR": (255, 125, 105),
    "CRITICAL": (255, 85, 75),
    "CHAT": (180, 230, 160)
}


def tint_rgb(b, a=255):
    c = PALETTE[int(EMIT_CID[b])]

    return (
        int(c[0] * 255),
        int(c[1] * 255),
        int(c[2] * 255),
        a
    )


def scale(g):
    return max(
        0.55,
        min(1.0, g.width / 900.0, g.height / 640.0)
    )


def panel(ui, x, y, w, h):
    """Общая деревянная панель интерфейса."""
    ui.rect(
        x - 4, y - 4,
        w + 8, h + 8,
        (0, 0, 0, 155)
    )

    ui.rect(
        x, y, w, h,
        PANEL0
    )

    ui.border(
        x, y, w, h,
        2,
        WOOD_BORDER
    )

    # Внутренняя тонкая подсветка рамки.
    ui.border(
        x + 4, y + 4,
        w - 8, h - 8,
        1,
        (105, 72, 49, 190)
    )


def slot(ui, x, y, s, block, selected=False, label=None, hover=False):
    """Слот с текстурой slot.png."""
    ui.slot_image(x, y, s)

    if hover:
        ui.border(
            x, y, s, s,
            2,
            WOOD_BORDER_LIGHT
        )

    if selected:
        ui.border(
            x - 3, y - 3,
            s + 6, s + 6,
            3,
            (222, 190, 151, 255)
        )

    if block:
        ui.icon(
            block,
            x + s / 2,
            y + s / 2,
            s * 0.66
        )

        if EMIT_LVL[block] > 0:
            ui.rect(
                x + 4,
                y + 2,
                s - 8,
                2,
                tint_rgb(block, 230)
            )

    if label:
        ui.text(
            label,
            x + 5,
            y + s - 4,
            9,
            (255, 245, 232, 255),
            "left",
            "top",
            shadow=True
        )


# --------------------------------------------------
# HUD
# --------------------------------------------------

def draw_hud(g, ui, with_hotbar=True):
    W, H, u = g.width, g.height, scale(g)

    cx, cy = W / 2, H / 2

    col = (
        (255, 214, 120, 255)
        if g.target is not None
        else (255, 245, 232, 255)
    )

    # Прицел
    for dx, dy, w, h in (
        (-9, -1, 6, 2),
        (3, -1, 6, 2),
        (-1, 3, 2, 6),
        (-1, -9, 2, 6)
    ):
        ui.rect(
            cx + dx * u - 1,
            cy + dy * u - 1,
            w * u + 2,
            h * u + 2,
            (0, 0, 0, 180)
        )

    for dx, dy, w, h in (
        (-9, -1, 6, 2),
        (3, -1, 6, 2),
        (-1, 3, 2, 6),
        (-1, -9, 2, 6)
    ):
        ui.rect(
            cx + dx * u,
            cy + dy * u,
            w * u,
            h * u,
            col
        )

    ui.rect(cx - 1, cy - 1, 2, 2, col)

    # Хотбар
    if with_hotbar:
        s = 50 * u
        gap = 6 * u

        total = 9 * s + 8 * gap

        x0 = (W - total) / 2
        y0 = 16 * u

        # Общую чёрную подложку убрали:
        # теперь каждый слот использует slot.png.
        for i, b in enumerate(g.hotbar):
            slot(
                ui,
                x0 + i * (s + gap),
                y0,
                s,
                b,
                i == g.sel,
                str(i + 1)
            )

        age = time.time() - g.sel_changed

        if age < 2.2:
            a = int(
                255 * min(1.0, (2.2 - age) / 0.6)
            )

            b = g.hotbar[g.sel]

            ui.text(
                NAMES[b],
                W / 2,
                y0 + s + 30 * u,
                13,
                (255, 245, 232, a),
                "center",
                bold=True,
                shadow=True
            )

            if EMIT_LVL[b] > 0:
                ui.text(
                    f"свет {int(EMIT_LVL[b])}",
                    W / 2,
                    y0 + s + 15 * u,
                    10,
                    (*tint_rgb(b)[:3], a),
                    "center",
                    shadow=True
                )

    if g.state == "console":
        return

    if g.show_hud:
        for i, line in enumerate(g.hud_lines):
            ui.text(
                line,
                12,
                H - 18 - i * 16,
                10,
                (255, 245, 232, 255),
                shadow=True
            )

    if g.state == "chat":
        draw_chat(g, ui, u)
        return

    now = time.time()

    for i, line in enumerate(
        reversed(g.console.recent(6.0, 6))
    ):
        t, lvl, text = line

        a = int(
            255 * min(1.0, (6.0 - (now - t)) / 1.5)
        )

        c = LEVEL_COL.get(lvl, (255, 245, 232))

        ui.text(
            text,
            14,
            92 * u + 20 + i * 17,
            10,
            (*c, a),
            shadow=True
        )


def draw_chat(g, ui, u):
    w = min(g.width - 28, 720)
    x = 14
    y0 = 98 * u
    h = 28

    ui.rect(
        x, y0, w, h,
        (42, 27, 19, 240)
    )

    ui.border(
        x, y0, w, h,
        2,
        WOOD_BORDER
    )

    caret = (
        "|"
        if int(time.time() * 2) % 2 == 0
        else ""
    )

    ui.text(
        "> " + g.chat_input + caret,
        x + 8,
        y0 + h / 2,
        11,
        (255, 245, 232, 255),
        ay="center"
    )

    for i, line in enumerate(
        reversed(g.console.recent(1e9, 12))
    ):
        t, lvl, text = line
        yy = y0 + h + 8 + i * 17

        ui.rect(
            x, yy - 4, w, 17,
            (42, 27, 19, 205)
        )

        ui.text(
            text,
            x + 8,
            yy,
            10,
            (*LEVEL_COL.get(lvl, (255, 245, 232)), 255)
        )

    ui.text(
        "Enter — отправить · Esc — закрыть · /команда — консольная команда",
        x + w,
        y0 - 14,
        9,
        (218, 190, 160, 255),
        "right"
    )


# --------------------------------------------------
# Пауза и настройки
# --------------------------------------------------

def draw_pause(g, ui):
    W, H, u = g.width, g.height, scale(g)

    ui.rect(
        0, 0, W, H,
        (0, 0, 0, 185)
    )

    pw = 380 * u
    rows = 6
    ph = (120 + rows * 58) * u

    px = (W - pw) / 2
    py = (H - ph) / 2

    panel(ui, px, py, pw, ph)

    ui.text(
        "ACRYLIC",
        W / 2,
        py + ph - 52 * u,
        26,
        (255, 245, 232, 255),
        "center",
        bold=True
    )

    ui.text(
        "пауза" if g.menu_page == "main" else "настройки",
        W / 2,
        py + ph - 76 * u,
        11,
        (218, 190, 160, 255),
        "center"
    )

    bw = 300 * u
    bh = 44 * u
    bx = W / 2 - 150 * u

    y = py + ph - 100 * u - bh

    if g.menu_page == "main":

        items = (
            ("resume", "Продолжить"),
            ("inventory", "Инвентарь"),
            ("settings", "Настройки"),
            ("console", "Консоль"),
            ("leave", "Отключиться" if g.net else "В главное меню"),
            ("quit", "Выйти из игры")
        )

        for ident, label in items:
            ui.button(
                ident,
                bx, y,
                bw, bh,
                label,
                12
            )

            y -= 58 * u

    else:
        cfg = g.cfg

        for key, label, val in (
            ("rd", "Дальность прорисовки", f"{g.rend.rd}"),
            ("sens", "Чувствительность мыши", f"{cfg['sensitivity']:.2f}"),
            ("fov", "Угол обзора", f"{cfg['fov']}")
        ):
            ui.text(
                label,
                bx,
                y + bh / 2,
                10,
                (255, 245, 232, 255),
                ay="center"
            )

            ui.button(
                ("set", key, -1),
                bx + bw - 130 * u,
                y,
                34 * u,
                bh,
                "-",
                14
            )

            ui.text(
                val,
                bx + bw - 63 * u,
                y + bh / 2,
                11,
                (255, 245, 232, 255),
                "center",
                "center"
            )

            ui.button(
                ("set", key, 1),
                bx + bw - 34 * u,
                y,
                34 * u,
                bh,
                "+",
                14
            )

            y -= 58 * u

        ui.button(
            ("set", "particles", 0),
            bx, y,
            bw, bh,
            "Частицы: " + ("вкл" if cfg["particles"] else "выкл"),
            11
        )

        y -= 58 * u

        ui.button(
            "back",
            bx, y,
            bw, bh,
            "Назад",
            12
        )

    ui.text(
        "Esc — продолжить" if g.state == "pause" else "Esc — назад",
        W / 2,
        py - 18 * u,
        9,
        (218, 190, 160, 255),
        "center"
    )


# --------------------------------------------------
# Инвентарь
# --------------------------------------------------

def draw_inventory(g, ui):
    W, H, u = g.width, g.height, scale(g)

    ui.rect(
        0, 0, W, H,
        (0, 0, 0, 185)
    )

    pw = 780 * u
    ph = 500 * u

    px = (W - pw) / 2
    py = (H - ph) / 2

    panel(ui, px, py, pw, ph)

    ui.text(
        "Инвентарь",
        px + 28 * u,
        py + ph - 44 * u,
        18,
        (255, 245, 232, 255),
        bold=True
    )

    ui.text(
        "Выберите слот внизу и нажмите предмет — или наведите на предмет и нажмите 1–9",
        px + 28 * u,
        py + ph - 66 * u,
        9,
        (218, 190, 160, 255)
    )

    tabs = ["Все"] + [c[0] for c in CATEGORIES]

    tx = px + 28 * u

    for i, name in enumerate(tabs):
        w = (70 if i == 0 else 130) * u

        ui.button(
            ("tab", i),
            tx,
            py + ph - 108 * u,
            w,
            28 * u,
            name,
            10
        )

        if i == g.inv_tab:
            ui.border(
                tx, py + ph - 108 * u,
                w, 28 * u,
                2,
                WOOD_BORDER_LIGHT
            )

        tx += w + 8 * u

    items = (
        ITEMS
        if g.inv_tab == 0
        else CATEGORIES[g.inv_tab - 1][1]
    )

    cell = 66 * u
    gap = 10 * u
    cols = 5

    top = py + ph - 130 * u

    g.hover_item = None

    for i, b in enumerate(items):
        r, c = divmod(i, cols)

        x = px + 28 * u + c * (cell + gap)
        y = top - (r + 1) * cell - r * gap

        mx, my = ui.mouse

        hov = (
            x <= mx <= x + cell
            and y <= my <= y + cell
        )

        if hov:
            g.hover_item = b

        slot(
            ui,
            x, y,
            cell,
            b,
            b == g.hotbar[g.sel],
            None,
            hov
        )

        ui.areas.append(
            (("item", b), x, y, cell, cell)
        )

    shown = (
        g.hover_item
        if g.hover_item is not None
        else g.hotbar[g.sel]
    )

    cx = px + 428 * u
    cy = py + 152 * u
    cw = 324 * u
    ch = 218 * u

    ui.rect(
        cx, cy, cw, ch,
        (42, 27, 19, 240)
    )

    ui.border(
        cx, cy, cw, ch,
        2,
        WOOD_BORDER
    )

    if EMIT_LVL[shown] > 0:
        ui.rect(
            cx + cw / 2 - 52 * u,
            cy + ch - 118 * u,
            104 * u,
            104 * u,
            tint_rgb(shown, 30)
        )

    ui.icon(
        shown,
        cx + cw / 2,
        cy + ch - 66 * u,
        84 * u
    )

    ui.text(
        NAMES[shown],
        cx + cw / 2,
        cy + ch - 128 * u,
        14,
        (255, 245, 232, 255),
        "center",
        bold=True
    )

    ui.text(
        DESC.get(shown, ""),
        cx + 16 * u,
        cy + ch - 146 * u,
        10,
        (218, 190, 160, 255),
        "left",
        "top",
        width=int(cw - 32 * u)
    )

    if EMIT_LVL[shown] > 0:
        ui.rect(
            cx + 16 * u,
            cy + 14 * u,
            10 * u,
            10 * u,
            tint_rgb(shown)
        )

        ui.text(
            f"Свет {int(EMIT_LVL[shown])}" +
            ("  ·  ставится на опору" if shown == TORCH else ""),
            cx + 32 * u,
            cy + 19 * u,
            10,
            (255, 245, 232, 255),
            ay="center"
        )

    ui.text(
        "Панель быстрого доступа",
        px + (pw - 586 * u) / 2,
        py + 106 * u,
        10,
        (218, 190, 160, 255)
    )

    s = 58 * u
    gp = 8 * u

    x0 = px + (pw - (9 * s + 8 * gp)) / 2

    for i, b in enumerate(g.hotbar):
        x = x0 + i * (s + gp)
        y = py + 36 * u

        mx, my = ui.mouse

        hov = (
            x <= mx <= x + s
            and y <= my <= y + s
        )

        slot(
            ui,
            x, y,
            s,
            b,
            i == g.sel,
            str(i + 1),
            hov
        )

        ui.areas.append(
            (("slot", i), x, y, s, s)
        )

    ui.text(
        "E / Esc — закрыть",
        px + pw - 20 * u,
        py + 14 * u,
        9,
        (218, 190, 160, 255),
        "right"
    )


# --------------------------------------------------
# Консоль
# --------------------------------------------------

def draw_console(g, ui):
    W, H, u = g.width, g.height, scale(g)

    w = min(W - 32, 1000)
    h = min(H - 100, 440)

    x = 16
    y = H - 16 - h

    panel(ui, x, y, w, h)

    ui.text(
        "Консоль",
        x + 14,
        y + h - 22,
        12,
        (255, 245, 232, 255),
        bold=True
    )

    ui.text(
        "help — команды · ↑↓ история · PgUp/PgDn прокрутка · Esc/` закрыть",
        x + w - 14,
        y + h - 21,
        9,
        (218, 190, 160, 255),
        "right"
    )

    rows = int((h - 74) / 17)

    with g.console._lock:
        lines = list(g.console.lines)

    g.console.scroll = max(
        0,
        min(
            g.console.scroll,
            max(0, len(lines) - rows)
        )
    )

    end = len(lines) - g.console.scroll

    view = lines[max(0, end - rows):end]

    for i, (t, lvl, text) in enumerate(view):
        yy = y + 46 + (len(view) - 1 - i) * 17

        c = LEVEL_COL.get(lvl, (255, 245, 232))

        ts = time.strftime(
            "%H:%M:%S",
            time.localtime(t)
        )

        ui.text(
            ts,
            x + 14,
            yy,
            9,
            (174, 146, 121, 255)
        )

        ui.text(
            text,
            x + 78,
            yy,
            10,
            (*c, 255)
        )

    ui.rect(
        x + 10,
        y + 10,
        w - 20,
        26,
        (42, 27, 19, 255)
    )

    ui.border(
        x + 10,
        y + 10,
        w - 20,
        26,
        1,
        WOOD_BORDER
    )

    caret = (
        "|"
        if int(time.time() * 2) % 2 == 0
        else ""
    )

    ui.text(
        "> " + g.console.input + caret,
        x + 18,
        y + 23,
        11,
        (255, 245, 232, 255),
        ay="center"
    )
