"""Процедурный атлас 8x8 тайла по 16x16 (строка 0 = верх картинки).
Стилизация под Minecraft: приглушённые палитры, аккуратный шум,
правильные паттерны (кирпичи, доски, кольца дерева, кристаллы)."""
import os

import numpy as np
from .blocks import ATLAS_GRID
from .config import ROOT, asset_dirs

TILE = 16
BLOCKS_DIR = os.path.join(ROOT, "textures", "blocks")        # куда пишет редактор
BLOCKS_DIRS = list(reversed(asset_dirs("textures", "blocks")))  # вшитые → поверх них файлы рядом с exe        # переопределения: tile_00.png … tile_63.png (правятся в редакторе)


def _make_atlas_base() -> np.ndarray:
    rng = np.random.default_rng(7)
    T = 16
    atlas = np.full((ATLAS_GRID * T, ATLAS_GRID * T, 4), 255, np.uint8)
    yy, xx = np.mgrid[0:T, 0:T]

    # ---- утилиты ---------------------------------------------------------
    def noisy(base, var):
        """Плоский цвет + равномерный шум (как в MC — 2-3 оттенка на тайл)."""
        n = rng.integers(-var, var + 1, (T, T, 1))
        return np.array(base, np.int32)[None, None, :] + n

    def put(i, tile, alpha=None):
        """Кладёт тайл в атлас. Обрезает по T×T и клипует в 0..255."""
        r, c = divmod(i, ATLAS_GRID)
        region = np.asarray(tile)[:T, :T]
        h, w = region.shape[:2]
        atlas[r*T:r*T+h, c*T:c*T+w, :3] = np.clip(region, 0, 255).astype(np.uint8)
        if alpha is not None:
            a = np.asarray(alpha)[:T, :T]
            atlas[r*T:r*T+h, c*T:c*T+w, 3] = a.astype(np.uint8)

    def shade(tile, mask, delta):
        """Затемнить/осветлить пиксели по маске."""
        tile[mask] = np.clip(tile[mask] + delta, 0, 255)

    def stroke(tile, x, y, ex, ey, color):
        """Линия Брезенхэма-стайл с клипом по границам тайла."""
        steps = max(abs(ex - x), abs(ey - y)) + 1
        xs = np.linspace(x, ex, steps).round().astype(int)
        ys = np.linspace(y, ey, steps).round().astype(int)
        xs = np.clip(xs, 0, T - 1)
        ys = np.clip(ys, 0, T - 1)
        tile[ys, xs] = color

    def speckle(tile, prob, color, size=1):
        """Мелкие вкрапления как руда/камешки."""
        m = rng.random((T, T)) < prob
        if size == 1:
            tile[m] = color
        else:
            ys, xs = np.where(m)
            for y, x in zip(ys, xs):
                y2 = min(T, y + size)
                x2 = min(T, x + size)
                tile[y:y2, x:x2] = color

    # ---- базовая палитра (приглушённая, MC-подобная) ---------------------
    GRASS_TOP   = (95, 159, 53)
    GRASS_DARK  = (76, 132, 44)
    GRASS_LIGHT = (114, 178, 66)
    DIRT        = (134, 96, 67)
    DIRT_DARK   = (110, 78, 54)
    DIRT_LIGHT  = (150, 112, 80)
    STONE       = (125, 125, 125)
    STONE_DARK  = (105, 105, 105)
    STONE_LIGHT = (145, 145, 145)
    SAND        = (219, 207, 163)
    SAND_DARK   = (198, 186, 142)

    # 0. grass_top — две-три «волны» зелени + тёмные кустики
    grass_top = noisy(GRASS_TOP, 6)
    grass_top[rng.random((T, T)) < 0.18] = GRASS_DARK
    grass_top[rng.random((T, T)) < 0.10] = GRASS_LIGHT
    # лёгкие тёмные прожилки
    for _ in range(6):
        x, y = rng.integers(0, T, 2)
        stroke(grass_top, x, y, x + rng.integers(-3, 4), y + rng.integers(-2, 3), GRASS_DARK)

    # 2. dirt — комковатая земля
    dirt = noisy(DIRT, 6)
    dirt[rng.random((T, T)) < 0.22] = DIRT_DARK
    dirt[rng.random((T, T)) < 0.14] = DIRT_LIGHT
    # камешки
    speckle(dirt, 0.06, (95, 70, 52), size=1)
    speckle(dirt, 0.04, (170, 130, 95), size=1)

    # 1. grass_side — земля с травяной кромкой неровной глубины
    grass_side = dirt.copy()
    depth = 3 + (rng.random(T) * 2).astype(int)   # 3..4
    for x in range(T):
        d = depth[x]
        grass_side[:d, x] = grass_top[:d, x]
        # светлый край травы
        grass_side[d, x] = GRASS_DARK
    # тёмные корни в земле
    for _ in range(5):
        x = rng.integers(0, T)
        y = rng.integers(depth[x] + 1, T - 2)
        stroke(grass_side, x, y, x, min(T - 1, y + rng.integers(2, 4)), DIRT_DARK)

    # 3. stone — серый с трещинами
    stone = noisy(STONE, 5)
    stone[rng.random((T, T)) < 0.30] = STONE_DARK
    stone[rng.random((T, T)) < 0.20] = STONE_LIGHT
    # трещины
    for _ in range(4):
        x, y = rng.integers(1, T - 1, 2)
        stroke(stone, x, y, x + rng.integers(-2, 3), y + rng.integers(2, 5), STONE_DARK)
    speckle(stone, 0.05, (85, 85, 85))

    # 4. sand — с рябью
    sand = noisy(SAND, 4)
    sand[rng.random((T, T)) < 0.20] = SAND_DARK
    for y in range(0, T, 5):
        stroke(sand, 0, y, T - 1, y + 1, (208, 196, 152))

    # 5. wood_side — вертикальные волокна коры
    cols = rng.integers(-12, 13, (1, T, 1))
    wood_side = np.array((107, 81, 50), np.int32)[None, None, :] + cols + rng.integers(-4, 5, (T, T, 1))
    # тёмные прожилки по вертикали
    for x in rng.choice(T, 5, replace=False):
        wood_side[:, x] -= 18
    for x in rng.choice(T, 4, replace=False):
        wood_side[:, x] += 12

    # 6. wood_top — годичные кольца
    d = np.hypot(xx - 7.5, yy - 7.5)
    ring = ((d * 1.15).astype(int) % 2) * 14
    wood_top = np.array((168, 132, 80), np.int32)[None, None, :] - ring[:, :, None] + rng.integers(-3, 4, (T, T, 1))
    wood_top[d > 6.9] = (96, 72, 44)        # кора по краю
    wood_top[d < 1.2] = (140, 105, 64)      # сердцевина

    # 7. leaves — плотная листва с просветами
    leaves = noisy((60, 130, 45), 10)
    leaves[rng.random((T, T)) < 0.30] = (40, 96, 32)
    leaves[rng.random((T, T)) < 0.12] = (90, 160, 65)
    leaves[rng.random((T, T)) < 0.08] = (20, 60, 20)  # тень/просвет
    # прожилки
    for _ in range(8):
        x, y = rng.integers(0, T, 2)
        stroke(leaves, x, y, x + rng.integers(-2, 3), y + rng.integers(-2, 3), (35, 80, 28))

    # 8. glow — руда светящегося камня (glowstone-like)
    glow = noisy((196, 150, 80), 8)
    glow[rng.random((T, T)) < 0.35] = (245, 200, 110)
    glow[rng.random((T, T)) < 0.20] = (255, 230, 150)
    glow[rng.random((T, T)) < 0.12] = (150, 100, 50)
    speckle(glow, 0.06, (255, 245, 180), size=1)

    # 9. planks — доски с гвоздями
    planks = noisy((178, 140, 86), 4)
    for y in range(3, T, 4):
        planks[y, :] -= 35                 # тёмный шов
        if y + 1 < T:
            planks[y+1, :] -= 10
    # торцы досок (смещённые стыки)
    for b in range(4):
        x = (b * 7 + 4) % T
        y0 = b * 4
        y1 = min(T, y0 + 3)
        planks[y0:y1, x] -= 28
        # гвоздь
        if y0 + 1 < T:
            planks[y0+1, x] = (120, 90, 55)
    # лёгкие волокна
    for y in range(T):
        if y % 4 == 3:
            continue
        x = rng.integers(0, T)
        planks[y, x] -= 8

    # 10. bricks — кладка со смещением
    bricks = noisy((150, 72, 56), 6)
    mortar = np.array((188, 182, 172), np.int32)
    for y in range(T):
        if y % 4 == 3:                      # горизонтальный шов
            bricks[y, :] = mortar + rng.integers(-5, 6, (T, 3))
        else:
            off = 0 if (y // 4) % 2 == 0 else 4
            for x in range(T):
                if (x + off) % 8 == 0:      # вертикальный шов
                    bricks[y, x] = mortar + rng.integers(-5, 6, 3)
    # лёгкая неоднородность кирпича
    for _ in range(10):
        x, y = rng.integers(0, T, 2)
        if bricks[y, x, 0] > 100:
            bricks[y, x] -= 12

    # 11. water — полупрозрачный синий с бликами
    water = noisy((48, 100, 205), 6)
    water[rng.random((T, T)) < 0.12] = (80, 140, 230)
    water[rng.random((T, T)) < 0.08] = (30, 70, 160)

    # 12. torch (палочка + пламя) — с альфа-маской
    torch = np.zeros((T, T, 3), np.int32)
    t_alpha = np.zeros((T, T), np.uint8)
    t_alpha[5:16, 6:10] = 255
    # палочка
    stick = noisy((130, 92, 54), 8)
    torch[8:16, 6:10] = stick[8:16, 6:10]
    # пламя
    torch[5:8, 6:10] = (240, 150, 50)
    torch[5, 6:10] = (255, 236, 160)
    torch[6, 7:9] = (255, 220, 120)
    torch[7, 7:9] = (220, 120, 40)

    # кристалл-лампа
    def crystal(base):
        t = noisy(base, 6)
        t = t + (((xx + yy) // 4) % 2)[:, :, None] * 22
        t = t + (np.clip(1 - d / 9.5, 0, 1) * 60)[:, :, None]
        t[(xx % 8 == 0) | (yy % 8 == 0)] -= 50
        # блики
        t[rng.random((T, T)) < 0.06] = (255, 255, 255)
        return t

    for i, t in enumerate([grass_top, grass_side, dirt, stone, sand, wood_side, wood_top,
                           leaves, glow, planks, bricks, water]):
        put(i, t)
    put(12, torch, t_alpha)
    put(13, crystal((96, 196, 236)))
    put(14, crystal((206, 40, 74)))
    put(15, crystal((40, 190, 100)))

    # ---- верхний ряд расширений ------------------------------------------
    # 16. snow — мягкий снег с блеском
    snow = noisy((228, 240, 247), 3)
    snow[rng.random((T, T)) < 0.18] = (245, 250, 255)
    snow[rng.random((T, T)) < 0.10] = (205, 220, 235)
    put(16, snow)

    # 17. snow_grass (снег поверх земли)
    cap = yy < (5 + ((xx + 1) // 3 % 3))
    snow_dirt = np.where(cap[:, :, None], snow, dirt - 8)
    put(17, snow_dirt)

    # 18. mud / тёмная земля
    mud = noisy((80, 62, 50), 5)
    mud[rng.random((T, T)) < 0.25] = (62, 48, 40)
    for _ in range(4):
        x, y = rng.integers(0, T, 2)
        stroke(mud, x, y, x + rng.integers(-2, 3), y + rng.integers(-2, 3), (55, 44, 38))
    put(18, mud)

    # 19. bark — берёзовая кора с чёрными штрихами
    bark = noisy((222, 220, 200), 3)
    for _ in range(7):
        x = rng.integers(0, T)
        y = rng.integers(0, T)
        w = rng.integers(2, 6)
        bark[y, x:x+w] = (55, 52, 48)
        bark[(y + 1) % T, x:x+w//2] = (110, 105, 95)
    put(19, bark)

    # 20. birch_leaves — светлые листья берёзы
    birch = noisy((68, 126, 52), 8)
    birch[rng.random((T, T)) < 0.25] = (150, 190, 80)
    birch[rng.random((T, T)) < 0.15] = (45, 95, 40)
    for _ in range(5):
        x, y = rng.integers(0, T, 2)
        stroke(birch, x, y, x + rng.integers(-2, 3), y + rng.integers(-2, 3), (190, 215, 110))
    put(20, birch)

    # 34. lava — горячая вязкая поверхность с яркими раскалёнными жилами.
    lava = noisy((208, 66, 15), 10)
    lava[rng.random((T, T)) < 0.24] = (246, 112, 20)
    lava[rng.random((T, T)) < 0.12] = (255, 190, 48)
    for _ in range(11):
        x, y = rng.integers(0, T, 2)
        stroke(lava, x, y, x + rng.integers(-4, 5), y + rng.integers(1, 5), (255, 168, 38))
    put(34, lava)

    # 21. spruce_bark — тёмная кора с вертикальными волокнами
    grain = ((xx + (yy // 6 + xx // 3) % 2) % 5) - 2
    spruce = noisy((88, 55, 40), 5) + grain[:, :, None] * 8
    for x in rng.choice(T, 4, replace=False):
        spruce[:, x] -= 18
    # сучок
    spruce[5:8, 7:10] = (60, 38, 30)
    spruce[6, 8] = (150, 96, 55)
    put(21, spruce)

    # 22. spruce_needles — тёмная хвоя
    needles = noisy((38, 76, 64), 6)
    for y in (1, 6, 11):
        for x in (1, 6, 11):
            stroke(needles, x, y, x + 3, y + 3, (66, 110, 87))
            stroke(needles, x + 2, y, x + 3, y + 1, (98, 137, 105))
    needles[rng.random((T, T)) < 0.15] = (25, 55, 48)
    put(22, needles)

    # 23. willow bark — изогнутые волокна
    bend = np.array([0,0,1,1,2,2,3,3,3,3,2,2,1,1,0,0])[:, None]
    ridges = (xx + bend) % 6
    willow = noisy((112, 100, 64), 5)
    willow[ridges < 2] -= 30
    willow[ridges == 2] += 20
    put(23, willow)

    # 24. palm_fronds — листья пальмы
    fronds = noisy((55, 105, 62), 7)
    for x, y, length in [(1, 0, 11), (5, 5, 10), (9, 0, 7), (13, 2, 12)]:
        stroke(fronds, x, y, x + 1, y + length, (100, 145, 68))
        for j in range(y, y + length - 1, 3):
            stroke(fronds, x - 1, j, x, j + 2, (138, 165, 78))
            fronds[j+1:j+3, x+2] = (76, 128, 66)
    put(24, fronds)

    # 25. cactus — вертикальные рёбра + колючки
    cactus = noisy((70, 138, 78), 5) + ((xx % 5) - 2)[:, :, None] * 10
    for x, y in [(2, 2), (7, 7), (12, 3), (2, 12), (12, 13)]:
        cactus[y, x] = (215, 200, 146)
        cactus[y+1, max(0, x-1):x+1] = (80, 82, 50)
    put(25, cactus)

    # 26. crown — «корона» листвы
    crown = noisy((108, 158, 84), 5)
    crown[d > 6.8] -= 28
    crown[(np.abs(xx - yy) < 1) | (np.abs(xx + yy - 15) < 1)] -= 15
    crown[d < 2.4] = (180, 182, 94)
    put(26, crown)

    # ---- вырезки (27..32): прозрачный фон, чёрный = неиспользуемое ------
    for i in range(27, 33):
        spr = np.zeros((T, T, 3), np.uint8)
        dark, leaf, light = (48, 94, 42), (78, 135, 52), (143, 180, 72)
        if i == 31:
            dark, leaf, light = (132, 97, 54), (187, 145, 76), (225, 192, 116)

        def pen(x, y, ex, ey, color):
            stroke(spr, x, y, ex, ey, color)

        if i in (27, 31):        # 27 — куст, 31 — ветка
            for x, y, base in [(1, 8, 6), (4, 5, 7), (7, 8, 8),
                               (10, 3, 8), (14, 7, 10), (15, 11, 11)]:
                pen(base, 15, x, y, dark)
                pen(base - 1, 15, x, y + 1, leaf)
                if i == 31:
                    pen(x, y, x - 1, y + 2, light)
                else:
                    spr[y, x] = light
        elif i in (28, 29):      # 28 — мак, 29 — одуванчик
            pen(8, 15, 7, 6, dark)
            pen(8, 12, 4, 9, leaf)
            pen(8, 11, 11, 8, light)
            spr[9, 4:6] = light
            if i == 28:          # мак
                spr[3:6, 4:11] = (185, 42, 40)
                spr[2:4, 4:7] = (235, 70, 50)
                spr[2:4, 8:11] = (215, 55, 42)
                spr[5:7, 6:9] = (130, 35, 40)
                spr[4, 7:9] = (68, 42, 40)
            else:                # одуванчик
                for x, y in [(6, 1), (9, 2), (10, 4), (8, 6), (5, 6), (3, 4), (4, 2)]:
                    spr[y:y+2, x:x+2] = (242, 238, 210)
                spr[3:6, 6:9] = (225, 160, 45)
                spr[3, 7] = (255, 212, 66)
        elif i == 30:            # гриб
            for x, y in [(4, 4), (10, 1)]:
                pen(x, 15, x, y + 2, leaf)
                spr[y:y+5, x:x+2] = (118, 76, 46)
                spr[y:y+3, x] = (165, 114, 62)
            pen(7, 15, 2, 8, dark)
            pen(8, 15, 14, 6, light)
        else:                    # 32 — трава
            for x, y, b in [(1, 7, 7), (8, 2, 8), (14, 5, 9)]:
                pen(b, 15, x, y, light)
                for j in range(y + 2, 14, 3):
                    mid = round(x + (b - x) * (j - y) / (15 - y))
                    pen(mid, j, max(0, mid - 2), j - 2, leaf)
                    pen(mid, j, min(15, mid + 2), j - 2, dark)
        put(i, spr, spr.any(axis=2) * 255)

    # 33. ice — ледяной блок с трещинами-бликами
    ice = noisy((155, 208, 226), 3)
    ice[rng.random((T, T)) < 0.20] = (175, 222, 238)
    ice[rng.random((T, T)) < 0.10] = (130, 185, 210)
    for x, y, ex, ey in [(0, 10, 6, 5), (6, 5, 9, 5), (9, 5, 14, 0),
                         (6, 5, 5, 2), (8, 15, 15, 9)]:
        stroke(ice, x, y, ex, ey, (222, 242, 250))
    put(33, ice)

    # 35. door — пиксельная деревянная панель с рамой и ручкой.
    door = noisy((126, 83, 49), 5)
    door[:, :2] = (73, 48, 31)
    door[:, 14:] = (73, 48, 31)
    door[:2, :] = (73, 48, 31)
    door[14:, :] = (73, 48, 31)
    for x in (4, 8, 12):
        door[:, x:x+1] -= 18
        door[3:13, x+1:x+2] += 12
    door[7:9, 12:14] = (226, 180, 78)
    put(35, door)

    # 36. bed — красное покрывало с белой подушкой и тёмным кантом.
    bed = noisy((174, 45, 48), 5)
    bed[:5, :] = (225, 222, 205)
    bed[:5, :2] = (128, 118, 104)
    bed[:5, 14:] = (128, 118, 104)
    bed[5:7, :] = (118, 70, 52)
    bed[12:14, :] = (118, 70, 52)
    for x in (3, 8, 13):
        bed[8:11, x:x+1] = (205, 76, 72)
    put(36, bed)

    return atlas


def tile_override_path(i):
    return os.path.join(BLOCKS_DIR, "tile_%02d.png" % int(i))


def blocks_stamp():
    """Отпечаток папок с переопределениями — по нему игра понимает, что атлас пора перечитать."""
    out = []
    for d in BLOCKS_DIRS:
        try:
            out.extend((os.path.join(d, f), os.stat(os.path.join(d, f)).st_mtime_ns)
                       for f in sorted(os.listdir(d)) if f.lower().endswith(".png"))
        except OSError:
            pass
    return tuple(out)


def apply_overrides(atlas: np.ndarray) -> np.ndarray:
    """Накладывает на атлас файлы textures/blocks/tile_NN.png (PNG любого размера приводится к 16x16).
    Сначала берутся тайлы, вшитые в exe, затем — лежащие рядом с exe (они важнее)."""
    dirs = [d for d in BLOCKS_DIRS if os.path.isdir(d)]
    if not dirs:
        return atlas
    try:
        from PIL import Image
    except ImportError:
        return atlas
    for d in dirs:
        for i in range(ATLAS_GRID * ATLAS_GRID):
            path = os.path.join(d, "tile_%02d.png" % i)
            if not os.path.isfile(path):
                continue
            try:
                im = Image.open(path).convert("RGBA")
                if im.size != (TILE, TILE):
                    im = im.resize((TILE, TILE), Image.NEAREST)
                r, c = divmod(i, ATLAS_GRID)
                atlas[r * TILE:(r + 1) * TILE, c * TILE:(c + 1) * TILE] = np.asarray(im, dtype=np.uint8)
            except Exception:
                continue                               # битый файл не должен ронять запуск игры
    return atlas


def make_atlas() -> np.ndarray:
    return apply_overrides(_make_atlas_base())
