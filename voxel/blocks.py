"""Блоки, текстурные тайлы, излучение света, категории инвентаря."""
import numpy as np

(AIR, GRASS, DIRT, STONE, SAND, WOOD, LEAVES, GLOW, PLANKS, BRICK, WATER,
 TORCH, MOON, RUBY, EMERALD) = range(15)
(SNOW, MUD, BIRCH, BIRCH_LEAVES, SPRUCE, NEEDLES, WILLOW, WILLOW_LEAVES,
 CACTUS, TUFT, POPPY, DAISY, REED, DRY_GRASS, FERN, ICE, LAVA,
 DOOR, DOOR_TOP, DOOR_OPEN, DOOR_TOP_OPEN, BED) = range(15, 37)
BED_HEAD = 37
DOOR_X, DOOR_TOP_X, DOOR_OPEN_X, DOOR_TOP_OPEN_X = range(38, 42)
ATLAS_GRID = 8
NAMES = ["Воздух", "Трава", "Земля", "Камень", "Песок", "Дерево", "Листва", "Светокамень",
         "Доски", "Кирпич", "Вода", "Факел", "Лунный кристалл", "Рубиновая лампа", "Изумрудная лампа"]
NAMES += ["Снег", "Ил", "Берёза", "Берёзовая листва", "Ель", "Хвоя", "Ива", "Ивовая листва",
          "Кактус", "Пучок травы", "Мак", "Ромашка", "Камыш", "Сухая трава", "Папоротник", "Лёд", "Лава",
          "Дверь", "Верх двери", "Открытая дверь", "Верх открытой двери", "Кровать", "Голова кровати"]
NAMES += ["Дверь (ось X)", "Верх двери (ось X)", "Открытая дверь (ось X)", "Верх открытой двери (ось X)"]
NB = len(NAMES)

SOLID = np.zeros(NB, bool)              # непрозрачные и с коллизией
for _b in (GRASS, DIRT, STONE, SAND, WOOD, LEAVES, GLOW, PLANKS, BRICK, MOON, RUBY, EMERALD):
    SOLID[_b] = True
SOLID[SNOW:CACTUS + 1] = True
SOLID[ICE] = True
SOLID[DOOR] = True
SOLID[DOOR_TOP] = True
SOLID[DOOR_OPEN] = False
SOLID[DOOR_TOP_OPEN] = False
SOLID[DOOR_X] = True
SOLID[DOOR_TOP_X] = True
SOLID[DOOR_OPEN_X] = False
SOLID[DOOR_TOP_OPEN_X] = False
SOLID[BED] = True
SOLID[BED_HEAD] = True
IS_PLANT = np.zeros(NB, bool)
IS_PLANT[TUFT:FERN + 1] = True
TARGET = SOLID.copy()                   # в них можно целиться (факел проходим, но выбираем)
TARGET[IS_PLANT] = True
TARGET[TORCH] = True
TARGET[WATER] = True
TARGET[LAVA] = True
TARGET[DOOR_OPEN] = True
TARGET[DOOR_TOP_OPEN] = True
TARGET[DOOR_X:DOOR_TOP_OPEN_X + 1] = True
TARGET[BED_HEAD] = True

# цвета света: 0 янтарь, 1 факел, 2 лунный, 3 рубин, 4 изумруд
PALETTE = np.array([(1.0, 0.78, 0.50), (1.0, 0.62, 0.30), (0.45, 0.85, 1.0),
                    (1.0, 0.32, 0.40), (0.40, 1.0, 0.55), (1.0, 0.30, 0.045)], np.float32)
EMIT_LVL = np.zeros(NB, np.int16)
EMIT_CID = np.zeros(NB, np.int16)
for _b, _l, _c in ((GLOW, 15, 0), (TORCH, 13, 1), (MOON, 14, 2), (RUBY, 14, 3), (EMERALD, 14, 4), (LAVA, 15, 5)):
    EMIT_LVL[_b], EMIT_CID[_b] = _l, _c

(T_GRASS_TOP, T_GRASS_SIDE, T_DIRT, T_STONE, T_SAND, T_WOOD_SIDE, T_WOOD_TOP, T_LEAVES,
 T_GLOW, T_PLANKS, T_BRICK, T_WATER, T_TORCH, T_MOON, T_RUBY, T_EMERALD) = range(16)

# грани: 0:+x 1:-x 2:+y 3:-y 4:+z 5:-z
TILE_LUT = np.zeros((NB, 6), np.int32)


def _tiles(block, side, top=None, bottom=None):
    top = side if top is None else top
    bottom = side if bottom is None else bottom
    TILE_LUT[block] = [side, side, top, bottom, side, side]


_tiles(GRASS, T_GRASS_SIDE, T_GRASS_TOP, T_DIRT)
_tiles(DIRT, T_DIRT)
_tiles(STONE, T_STONE)
_tiles(SAND, T_SAND)
_tiles(WOOD, T_WOOD_SIDE, T_WOOD_TOP, T_WOOD_TOP)
_tiles(LEAVES, T_LEAVES)
_tiles(GLOW, T_GLOW)
_tiles(PLANKS, T_PLANKS)
_tiles(BRICK, T_BRICK)
_tiles(WATER, T_WATER)
_tiles(TORCH, T_TORCH)
_tiles(MOON, T_MOON)
_tiles(RUBY, T_RUBY)
_tiles(EMERALD, T_EMERALD)

_tiles(SNOW, 17, 16, T_DIRT)
_tiles(MUD, 18)
_tiles(BIRCH, 19, T_WOOD_TOP, T_WOOD_TOP)
_tiles(BIRCH_LEAVES, 20)
_tiles(SPRUCE, 21, T_WOOD_TOP, T_WOOD_TOP)
_tiles(NEEDLES, 22)
_tiles(WILLOW, 23, T_WOOD_TOP, T_WOOD_TOP)
_tiles(WILLOW_LEAVES, 24)
_tiles(CACTUS, 25, 26, 26)
for _b in range(TUFT, FERN + 1):
    _tiles(_b, 27 + _b - TUFT)
_tiles(ICE, 33)
_tiles(LAVA, 34)
_tiles(DOOR, 35)
_tiles(DOOR_TOP, 35)
_tiles(DOOR_OPEN, 35)
_tiles(DOOR_TOP_OPEN, 35)
_tiles(DOOR_X, 35)
_tiles(DOOR_TOP_X, 35)
_tiles(DOOR_OPEN_X, 35)
_tiles(DOOR_TOP_OPEN_X, 35)
_tiles(BED, 36, 36, T_PLANKS)
_tiles(BED_HEAD, 36, 36, T_PLANKS)

DESC = {
    SNOW: "Земля под снежной шапкой.", MUD: "Влажный тёмный ил с отмели.",
    BIRCH: "Светлая кора с угольными штрихами.", BIRCH_LEAVES: "Мелкие листья берёзы.",
    SPRUCE: "Смолистый еловый ствол.", NEEDLES: "Лапник с сизыми иголками.",
    WILLOW: "Ствол с извилистыми бороздами.", WILLOW_LEAVES: "Длинные свисающие пряди ивы.",
    CACTUS: "Ребристый стебель с колючками.", TUFT: "Молодые луговые травинки.",
    POPPY: "Алый цветок на тонком стебле.", DAISY: "Белые лепестки вокруг золотой серединки.",
    REED: "Высокий камыш с бурой метёлкой.", DRY_GRASS: "Выцветшие на солнце колоски.",
    FERN: "Резные перистые листья.", ICE: "Голубой лёд с тонкими трещинками.", LAVA: "Горячая вязкая лава, течёт медленно.",
    DOOR: "Деревянная дверь. Правая кнопка открывает и закрывает.",
    BED: "Кровать. Ставится на ровную поверхность.",
    GRASS: "Дёрн с живой травой.", DIRT: "Плодородная земля.", STONE: "Прочный серый камень.",
    SAND: "Мелкий тёплый песок.", WOOD: "Ствол с кольцами.", LEAVES: "Густая листва.",
    PLANKS: "Гладкие тёплые доски.", BRICK: "Обожжённый кирпич.",
    GLOW: "Тёплый янтарный свет. Горит всегда.",
    TORCH: "Ставится на твёрдую опору. Мягкий огонёк.",
    MOON: "Холодный голубой свет, как луна.",
    RUBY: "Багряная лампа для таверн и подземелий.",
    EMERALD: "Зелёное сияние для садов и пещер.",
}
CATEGORIES = [("Строительные", [GRASS, DIRT, STONE, SAND, WOOD, LEAVES, PLANKS, BRICK]),
              ("Свет", [TORCH, GLOW, MOON, RUBY, EMERALD])]
CATEGORIES += [("Грунт и лёд", [SNOW, MUD, ICE]),
               ("Жидкости", [WATER, LAVA]),
               ("Деревья", [BIRCH, BIRCH_LEAVES, SPRUCE, NEEDLES, WILLOW, WILLOW_LEAVES]),
               ("Растения", [CACTUS, TUFT, POPPY, DAISY, REED, DRY_GRASS, FERN]),
              ("Мебель", [DOOR, BED])]
ITEMS = [b for _, lst in CATEGORIES for b in lst]
DEFAULT_HOTBAR = [STONE, PLANKS, BRICK, WOOD, TORCH, GLOW, MOON, RUBY, EMERALD]


def block_by_name(s: str):
    s = s.strip().lower()
    if s.isdigit() and int(s) in range(1, NB) and int(s) != WATER:
        return int(s)
    for b in ITEMS:
        if NAMES[b].lower() == s:
            return b
    for b in ITEMS:
        if s and s in NAMES[b].lower():
            return b
    return None
