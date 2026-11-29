
"""Acrylic HUD, pause, inventory and console."""
import math
import os
import time

from .blocks import (
    AIR, GRASS, DIRT, STONE, SAND, WOOD, LEAVES, PLANKS, BRICK, WATER, LAVA,
    TORCH, GLOW, MOON, RUBY, EMERALD, SNOW, MUD, ICE, BIRCH, SPRUCE,
    WILLOW, CACTUS, TUFT, POPPY, DAISY, REED, FERN, DOOR, BED,
    NAMES, DESC, CATEGORIES, ITEMS, EMIT_LVL, EMIT_CID, PALETTE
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


MC_PANEL = (198, 198, 198, 255)
MC_PANEL_LIGHT = (238, 238, 238, 255)
MC_PANEL_DARK = (85, 85, 85, 255)
MC_BUTTON = (160, 160, 160, 255)
MC_TEXT = (35, 35, 35, 255)
MC_SLOT = (139, 139, 139, 255)
MC_SLOT_DARK = (55, 55, 55, 255)


def mc_panel(ui, x, y, w, h):
    """Minecraft-like grey pixel panel with a hard bevel, no rounded corners."""
    ui.rect(x-4, y-4, w+8, h+8, (0,0,0,170))
    ui.rect(x, y, w, h, MC_PANEL)
    ui.rect(x, y+h-3, w, 3, MC_PANEL_LIGHT)
    ui.rect(x, y, w, 3, MC_PANEL_DARK)
    ui.rect(x, y, 3, h, MC_PANEL_LIGHT)
    ui.rect(x+w-3, y, 3, h, MC_PANEL_DARK)


def mc_button(ui, ident, x, y, w, h, label="", size=12, icon=None):
    mx, my = ui.mouse
    hover = x <= mx <= x+w and y <= my <= y+h
    fill = (190,190,190,255) if hover else MC_BUTTON
    ui.rect(x, y, w, h, fill)
    # Hard one-pixel bevel like the classic inventory buttons.
    ui.rect(x, y+h-2, w, 2, MC_PANEL_LIGHT)
    ui.rect(x, y, w, 2, MC_PANEL_DARK)
    ui.rect(x, y, 2, h, MC_PANEL_LIGHT)
    ui.rect(x+w-2, y, 2, h, MC_PANEL_DARK)
    if label:
        ui.text(label, x+w/2, y+h/2, size, MC_TEXT, "center", "center", shadow=False)
    if icon is not None:
        ui.icon(icon, x+w/2, y+h/2, min(w,h)*0.76)
    ui.areas.append((ident, x, y, w, h))


def mc_slot(ui, x, y, size, block=AIR, selected=False, hover=False, count=0):
    ui.rect(x, y, size, size, MC_SLOT_DARK)
    ui.rect(x+2, y+2, size-4, size-4, MC_SLOT)
    ui.rect(x+2, y+2, size-4, 2, (105,105,105,255))
    if selected or hover:
        ui.border(x-2, y-2, size+4, size+4, 2, (255,255,255,255))
    if block != AIR:
        ui.icon(block, x+size/2, y+size/2, size*.68)
    if count > 1:
        ui.text(str(count), x+size-3, y+3, 10, (255,255,255,255), "right", shadow=True)


def acrylic_slot(ui, x, y, size, block=AIR, selected=False, hover=False, count=0):
    """Acrylic's warm, beveled inventory cell with readable block icon/count."""
    ui.rect(x, y, size, size, (20, 16, 14, 255))
    ui.rect(x+2, y+2, size-4, size-4, (53, 37, 27, 255))
    ui.rect(x+3, y+3, size-6, 2, (112, 78, 52, 255))
    ui.border(x, y, size, size, 2, WOOD_BORDER_LIGHT if selected else WOOD_BORDER)
    if selected or hover:
        ui.border(x-2, y-2, size+4, size+4, 2, (236, 196, 133, 255) if selected else (176, 143, 103, 255))
    if block != AIR:
        ui.icon(block, x+size/2, y+size/2+1, size*.70)
    if count > 1:
        ui.text(str(count), x+size-4, y+3, max(8, size*.22), (255, 250, 239, 255), "right", shadow=True)


def acrylic_icon_button(ui, ident, x, y, size, block, selected=False):
    mx, my = ui.mouse
    hover = x <= mx <= x+size and y <= my <= y+size
    bg = (104, 70, 46, 255) if hover else (43, 31, 24, 255)
    ui.rect(x, y, size, size, bg)
    ui.border(x, y, size, size, 2, WOOD_BORDER_LIGHT if selected or hover else WOOD_BORDER)
    ui.icon(block, x+size/2, y+size/2, size*.72)
    if selected:
        ui.border(x-2, y-2, size+4, size+4, 2, (242, 207, 151, 255))
    ui.areas.append((ident, x, y, size, size))


def _craft_available(g, ingredients):
    return all(g._inventory_count(block) >= count for block, count in ingredients)


def _craft_card(g, ui, ident, x, y, w, h, output, count, label, ingredients, u):
    available = _craft_available(g, ingredients)
    mx, my = ui.mouse
    hover = x <= mx <= x+w and y <= my <= y+h
    fill = (67, 48, 34, 248) if available else (34, 28, 25, 225)
    if hover and available:
        fill = (91, 64, 43, 255)
    ui.rect(x, y, w, h, fill)
    ui.border(x, y, w, h, 1.5*u, WOOD_BORDER_LIGHT if hover and available else WOOD_BORDER)
    ui.slot_image(x+5*u, y+5*u, h-10*u, 255 if available else 130)
    ui.icon(output, x+h*.50, y+h*.50, h*.58, alpha=255 if available else 120)
    ui.text(f"{label}  ×{count}", x+h+8*u, y+h*.62, 9*u,
            (255, 244, 224, 255) if available else (156, 139, 124, 255), "left", "center")
    mat = "  +  ".join(f"{n}×{NAMES[b]}" for b, n in ingredients)
    ui.text(mat, x+h+8*u, y+h*.30, 7*u, (207, 179, 148, 255), "left", "center")
    ui.areas.append((ident, x, y, w, h))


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

def draw_hud(g, ui, with_hotbar=True, with_chat=True):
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

    # 3D рука и предмет рисуются отдельным viewmodel-рендерером в игровом кадре.

    # Pixel health bar (20 half-heart points), placed just above the hotbar.
    if with_hotbar and getattr(g, "gamemode", "survival") == "survival":
        health = max(0.0, min(float(getattr(g.player, "max_health", 20.0)),
                              float(getattr(g.player, "health", 20.0))))
        total_cells, cell_w, gap, bar_h = 20, 7 * u, 2 * u, 9 * u
        bar_w = total_cells * cell_w + (total_cells - 1) * gap
        bar_x = (W - bar_w) / 2
        bar_y = 16 * u + 50 * u + 13 * u
        ui.rect(bar_x - 4*u, bar_y - 3*u, bar_w + 8*u, bar_h + 6*u, (16, 13, 18, 225))
        ui.border(bar_x - 4*u, bar_y - 3*u, bar_w + 8*u, bar_h + 6*u, max(1, 1.5*u), (102, 67, 56, 255))
        for i in range(total_cells):
            x = bar_x + i * (cell_w + gap)
            ui.rect(x, bar_y, cell_w, bar_h, (58, 31, 37, 255))
            if health > i:
                ratio = min(1.0, health - i)
                fill_w = max(0.0, (cell_w - 2*u) * ratio)
                ui.rect(x + u, bar_y + u, fill_w, bar_h - 2*u, (196, 48, 61, 255))
                if fill_w > 2*u:
                    ui.rect(x + u, bar_y + bar_h - 3*u, fill_w, u, (244, 111, 113, 255))

    # Mining progress: compact segmented meter below the crosshair.
    if getattr(g, "_breaking", False) and getattr(g, "_break_target", None) is not None:
        progress = max(0.0, min(1.0, float(getattr(g, "_break_progress", 0.0))))
        bw, bh = 88*u, 7*u
        bx, by = cx - bw/2, cy - 25*u
        ui.rect(bx - 3*u, by - 3*u, bw + 6*u, bh + 6*u, (18, 14, 15, 220))
        ui.border(bx - 3*u, by - 3*u, bw + 6*u, bh + 6*u, u, (118, 86, 63, 255))
        ui.rect(bx, by, bw * progress, bh, (215, 151, 73, 255))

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
            sx = x0 + i * (s + gap)
            slot(ui, sx, y0, s, b, i == g.sel, str(i + 1))
            if getattr(g, "gamemode", "creative") == "survival":
                count = int(g.hotbar_counts[i])
                if count > 0:
                    ui.text(str(count), sx + s - 4, y0 + 4, 9,
                            (255, 255, 255, 255), "right", bold=True, shadow=True)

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
        if with_chat:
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
    """Focused, readable chat; system logs stay in the console, not in chat."""
    x, y = 18*u, 18*u
    w = min(g.width - 36*u, 760*u)
    input_h = 42*u
    all_lines = list(getattr(g, "chat_messages", ()))
    scroll = max(0, int(getattr(g, "chat_scroll", 0)))
    end = max(0, len(all_lines) - scroll)
    lines = all_lines[max(0, end-8):end]
    panel_h = input_h + max(1, len(lines))*20*u + 20*u
    panel(ui, x, y, w, panel_h)
    ui.text("ЧАТ МИРА", x+12*u, y+panel_h-15*u, 9*u, (230, 190, 145, 255), "left", "center", bold=True)
    ui.text("↑↓ история   PgUp/PgDn прокрутка", x+w-12*u, y+panel_h-15*u,
            7*u, (178, 150, 126, 255), "right", "center")
    caret = "▏" if int(time.time()*2)%2 == 0 else ""
    ui.rect(x+9*u, y+8*u, w-18*u, input_h-10*u, (22, 18, 16, 255))
    ui.border(x+9*u, y+8*u, w-18*u, input_h-10*u, 1*u, WOOD_BORDER_LIGHT)
    ui.text(g.chat_input + caret, x+18*u, y+input_h/2+2*u, 11*u,
            (255, 248, 235, 255), "left", "center")
    for i, (stamp, nick, message) in enumerate(reversed(lines)):
        yy = y + input_h + 13*u + i*20*u
        age = max(0.0, time.time()-stamp)
        alpha = 255 if age < 90 else max(120, int(255-(age-90)*1.2))
        ui.text(f"{nick}:", x+12*u, yy, 9*u, (225, 177, 119, alpha), "left", "center", bold=True)
        ui.text(message, x+82*u, yy, 9*u, (240, 235, 224, alpha), "left", "center",
                width=int(w-96*u))
    ui.text("Enter - отправить    Esc - закрыть    /команда - выполнить команду",
            x+w, y-10*u, 7*u, (202, 174, 145, 255), "right")


# --------------------------------------------------
# Пауза и настройки Acrylic
# --------------------------------------------------

def draw_pause(g, ui):
    W, H, u = g.width, g.height, scale(g)
    ui.rect(0, 0, W, H, (8, 9, 12, 178))
    pw, ph = 520*u, 610*u
    px, py = (W-pw)/2, (H-ph)/2
    panel(ui, px, py, pw, ph)
    ui.rect(px+2*u, py+ph-7*u, pw-4*u, 5*u, (199, 133, 77, 255))
    ui.text("НАСТРОЙКИ" if g.menu_page != "main" else "ПАУЗА", W/2, py+ph-44*u, 21*u, (255, 241, 220, 255), "center", "center", bold=True)
    ui.text("ACRYLIC  /  ПРОФИЛЬ И ПАРАМЕТРЫ" if g.menu_page != "main" else "ACRYLIC  /  МИР НА ПАУЗЕ", W/2, py+ph-72*u, 8*u,
            (191, 154, 119, 255), "center", "center")
    bw, bh = 420*u, 42*u
    bx = W/2-bw/2
    y = py+ph-128*u-bh
    if g.menu_page == "main":
        items = (("resume", "Продолжить"), ("inventory", "Инвентарь и создание"),
                 ("settings", "Настройки"), ("console", "Командная консоль"),
                 ("leave", "Сохранить и выйти в меню"), ("quit", "Закрыть Acrylic"))
        for n, (ident, label) in enumerate(items):
            ui.button(ident, bx, y, bw, bh, label, 11*u, accent=(n == 0))
            y -= 52*u
    else:
        cfg = g.cfg
        ui.text("ПРОФИЛЬ И ВИД", bx, y+bh/2, 9*u, (255, 220, 180, 255), "left", "center", bold=True)
        y -= 48*u
        ui.text("Ник игрока", bx, y+bh/2, 9*u, (244, 226, 204, 255), "left", "center")
        ui.field(("settings_field", "nick"), bx+112*u, y, 180*u, bh,
                 cfg.get("nick", "Player"), getattr(g, "settings_focus", "") == "nick", "Player")
        ui.button("choose_skin", bx+302*u, y, 160*u, bh, "Выбрать скин", 8*u)
        y -= 54*u
        skin = os.path.basename(getattr(g.viewmodel, "skin_path", "") or "default_skin.png")
        ui.text("Текущий скин: " + skin[:34], bx, y+bh/2, 7*u, (190, 163, 137, 255), "left", "center")
        y -= 49*u
        for key, label, val in (("rd", "Дальность прорисовки", f"{g.rend.rd} чанков"),
                                ("sens", "Чувствительность", f"{cfg['sensitivity']:.2f}"),
                                ("fov", "Поле зрения", f"{cfg['fov']}°"),
                                ("volume", "Громкость", f"{cfg['volume']:.0%}")):
            ui.text(label, bx, y+bh/2, 9*u, (244, 226, 204, 255), "left", "center")
            ui.button(("set", key, -1), bx+bw-146*u, y, 38*u, bh, "−", 14*u)
            ui.text(val, bx+bw-87*u, y+bh/2, 9*u, (255, 241, 220, 255), "center", "center")
            ui.button(("set", key, 1), bx+bw-38*u, y, 38*u, bh, "+", 14*u)
            y -= 48*u
        ui.button(("set", "particles", 0), bx, y, 165*u, bh,
                  "Частицы: " + ("вкл" if cfg["particles"] else "выкл"), 8*u)
        ui.button(("set", "bob", 0), bx+175*u, y, 175*u, bh,
                  "Покачивание: " + ("вкл" if cfg.get("view_bob", True) else "выкл"), 8*u)
        y -= 50*u
        ui.button("back", bx, y, bw, bh, "Назад", 10*u)
    ui.text("ESC - вернуться в игру", W/2, py-16*u, 8*u, (194, 166, 139, 255), "center")


# --------------------------------------------------
# Инвентарь и простое ремесло
# --------------------------------------------------

def draw_inventory(g, ui):
    W, H, u = g.width, g.height, scale(g)
    ui.rect(0, 0, W, H, (7, 8, 10, 178))
    pw, ph = 920*u, 590*u
    px, py = (W-pw)/2, (H-ph)/2
    panel(ui, px, py, pw, ph)
    ui.rect(px+2*u, py+ph-7*u, pw-4*u, 5*u, (199, 133, 77, 255))
    creative = getattr(g, "gamemode", "survival") == "creative"
    ui.text("АРСЕНАЛ" if creative else "РЮКЗАК", px+24*u, py+ph-36*u,
            18*u, (255, 241, 220, 255), "left", "center", bold=True)
    ui.text("Acrylic  /  блоки, снаряжение и ремесло", px+25*u, py+ph-58*u,
            7*u, (187, 153, 122, 255), "left", "center")

    # The character preview is a real Minecraft-UV 3D model using the active skin.
    # Flush the panel before the viewport clears its local depth buffer.
    ui.flush(reset=True)
    preview_x, preview_y = px+660*u, py+175*u
    preview_w, preview_h = 230*u, 300*u
    sc = ui.sc
    g.remote.draw_preview(g.viewmodel.skin_texture, g.get_framebuffer_size(),
                          (int(preview_x*sc), int(preview_y*sc),
                           int(preview_w*sc), int(preview_h*sc)),
                          g.viewmodel.skin_legacy)

    ui.text("ПЕРСОНАЖ", preview_x+preview_w/2, preview_y+preview_h+16*u,
            8*u, (222, 183, 140, 255), "center", "center", bold=True)
    skin_name = os.path.basename(g.viewmodel.skin_path) if getattr(g.viewmodel, "skin_path", "") else "default_skin.png"
    ui.text(f"Скин: {skin_name[:26]}", preview_x+preview_w/2, preview_y-14*u,
            7*u, (183, 155, 130, 255), "center", "center")

    if creative:
        # Icon-only category tabs: their block artwork describes the category.
        tabs = [GRASS, PLANKS, TORCH, SNOW, WATER, WOOD, POPPY, DOOR]
        tx = px+24*u
        tab_size = 38*u
        for i, block in enumerate(tabs):
            acrylic_icon_button(ui, ("tab", i), tx, py+ph-112*u, tab_size, block, i == g.inv_tab)
            tx += tab_size+7*u
        items = ITEMS if g.inv_tab == 0 else CATEGORIES[min(g.inv_tab-1, len(CATEGORIES)-1)][1]
        cell, gap, cols = 43*u, 6*u, 8
        top = py+ph-176*u
        g.hover_item = None
        for i, block in enumerate(items):
            row, col = divmod(i, cols)
            x = px+24*u+col*(cell+gap)
            y = top-(row+1)*cell-row*gap
            mx, my = ui.mouse
            hover = x <= mx <= x+cell and y <= my <= y+cell
            if hover:
                g.hover_item = block
            acrylic_slot(ui, x, y, cell, block, block == g.hotbar[g.sel], hover, 64)
            ui.areas.append((("item", block), x, y, cell, cell))
        shown = g.hover_item if g.hover_item is not None else (g.hotbar[g.sel] if g.hotbar[g.sel] != AIR else STONE)
        ui.text(NAMES[shown], px+24*u, py+184*u, 10*u, (255, 241, 220, 255), "left", "center", bold=True)
        ui.text(DESC.get(shown, ""), px+24*u, py+165*u, 7*u,
                (188, 159, 133, 255), "left", "center", width=int(520*u))
    else:
        ui.text("СУМКИ", px+24*u, py+ph-154*u, 8*u, (224, 184, 140, 255), "left", "center", bold=True)
        cell, gap = 40*u, 5*u
        top = py+ph-166*u
        for i, block in enumerate(g.main_inventory):
            row, col = divmod(i, 9)
            x = px+24*u+col*(cell+gap)
            y = top-(row+1)*cell-row*gap
            mx, my = ui.mouse
            hover = x <= mx <= x+cell and y <= my <= y+cell
            acrylic_slot(ui, x, y, cell, block, hover=hover, count=g.main_counts[i])
            ui.areas.append((("bag_slot", i), x, y, cell, cell))

        # Recipe cards are enabled only when the player has all ingredients.
        recipes = (
            ("planks", WOOD, 4, "Доски", ((WOOD, 1),)),
            ("brick", BRICK, 1, "Кирпич", ((STONE, 2),)),
            ("door", DOOR, 1, "Дверь", ((PLANKS, 4),)),
            ("bed", BED, 1, "Кровать", ((PLANKS, 3), (LEAVES, 2))),
        )
        ui.text("МАСТЕРСКАЯ", px+24*u, py+285*u, 8*u,
                (224, 184, 140, 255), "left", "center", bold=True)
        for i, (rid, output, amount, label, ingredients) in enumerate(recipes):
            col, row = i % 2, i // 2
            x = px+24*u+col*218*u
            y = py+236*u-row*51*u
            _craft_card(g, ui, ("craft", rid), x, y, 210*u, 44*u,
                        output, amount, label, ingredients, u)

    # Toolbar slots are always visible; clicking backpack slots swaps a whole stack
    # with the selected toolbar slot rather than silently deleting either stack.
    ui.text("ПАНЕЛЬ БЫСТРОГО ДОСТУПА", px+24*u, py+96*u, 8*u,
            (224, 184, 140, 255), "left", "center", bold=True)
    size, gap = 43*u, 6*u
    for i, block in enumerate(g.hotbar):
        x = px+24*u+i*(size+gap)
        y = py+42*u
        mx, my = ui.mouse
        hover = x <= mx <= x+size and y <= my <= y+size
        count = g.hotbar_counts[i] if not creative else 64
        acrylic_slot(ui, x, y, size, block, i == g.sel, hover, count)
        ui.areas.append((("slot", i), x, y, size, size))

    if creative and g.hover_item is not None:
        ui.text("ЛКМ - поместить блок в выбранный слот", px+24*u, py+112*u,
                7*u, (183, 155, 130, 255), "left", "center")
    else:
        ui.text("ЛКМ по ячейке сумки - обмен с выбранным слотом", px+24*u,
                py+112*u, 7*u, (183, 155, 130, 255), "left", "center")
    ui.text("E / Esc - закрыть", px+pw-22*u, py+18*u, 8*u,
            (183, 155, 130, 255), "right", "center")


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
