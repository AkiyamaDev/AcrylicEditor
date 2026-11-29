"""Связь игры с редактором (режим предпросмотра).

Игра запускается из редактора с флагом `--editor` (или переменной ACRYLIC_EDITOR=1) и тогда:
  • сама заходит в заранее подготовленный ПЛОСКИЙ мир «Editor Preview» (создаёт его, если нет);
  • в мире творческий режим, полдень, в чате и консоли есть тестовые строки — интерфейс не пустой;
  • каждые ~0.3 с читает layouts/_editor.json: когда в редакторе выбирают сцену (пауза, инвентарь, чат…),
    игра показывает именно этот экран; по запросу делает снимок мира без интерфейса для фона редактора;
  • мышь в игре не захватывается (чтобы можно было щёлкать по окну редактора); F8 — захватить/отпустить.
Обычный запуск игры (start.bat) этот модуль не затрагивает."""
import json
import logging
import os
import sys
import time

import pyglet

from .blocks import AIR, GRASS, DIRT, STONE, PLANKS, BRICK, WOOD, TORCH, DOOR, LEAVES
from .config import ROOT

LOG = logging.getLogger("pyvoxel")
DIR = os.path.join(ROOT, "layouts")
CMD = os.path.join(DIR, "_editor.json")
BG = {"menu": os.path.join(DIR, "_bg_menu.png"), "world": os.path.join(DIR, "_bg_world.png")}
WORLD_NAME = "Editor Preview"
WORLD_SCENES = ("pause", "settings", "inv", "play", "chat", "console")


def enabled():
    return "--editor" in sys.argv or os.environ.get("ACRYLIC_EDITOR") == "1"


class EditorLink:
    def __init__(self, g):
        self.g = g
        self.seq = None
        self._next = 0.0
        self._cap = None
        self._pending = None
        self._entering = False

    # ------------------------------------------------------------ запуск
    def start(self):
        g = self.g
        g._ed_free = True
        try:
            g.set_caption("Acrylic — предпросмотр для редактора (F8 — захват мыши)")
        except Exception:
            pass
        try:                                            # не применяем старую команду из прошлого сеанса
            with open(CMD, "r", encoding="utf-8") as f:
                self.seq = json.load(f).get("seq")
        except (OSError, ValueError):
            self.seq = None
        self._cap = "menu"
        pyglet.clock.schedule_once(lambda dt: self._enter_world(), 1.0)
        LOG.info("Режим предпросмотра: мир «%s», F8 — захват мыши", WORLD_NAME)

    def toggle_mouse(self):
        g = self.g
        g._ed_free = not g._ed_free
        if g.state == "play":
            g.set_exclusive_mouse(not g._ed_free)
            g.set_mouse_visible(g._ed_free)
        LOG.info("Мышь: %s", "свободна (для редактора)" if g._ed_free else "захвачена (игра)")

    # ------------------------------------------------------------ мир
    def in_world(self):
        return self.g.active_world_dir is not None

    def _enter_world(self):
        g = self.g
        if self.in_world() or self._entering:
            return
        self._entering = True
        try:
            g.refresh_world_list()
            entry = next((e for e in g.world_entries if e["name"] == WORLD_NAME), None)
            if entry is not None:
                g.start_singleplayer(entry)
            else:
                g.world_form = {"name": WORLD_NAME, "seed": "1"}
                g.world_type = "flat"
                g.create_singleplayer_world()
            self._prepare()
        except Exception:
            LOG.exception("Не удалось открыть мир предпросмотра")
        finally:
            self._entering = False
        pending, self._pending = self._pending, None
        if pending:
            self.apply(pending)
        pyglet.clock.schedule_once(lambda dt: setattr(self, "_cap", "world"), 3.0)   # когда чанки уже построены

    def _prepare(self):
        g = self.g
        g.gamemode = "creative"
        blocks = [GRASS, DIRT, STONE, PLANKS, BRICK, WOOD, TORCH, DOOR, LEAVES]
        g.hotbar = list(blocks)
        g.hotbar_counts = [64] * 9
        g.main_inventory = [STONE, PLANKS, BRICK, DIRT] + [AIR] * 23
        g.main_counts = [32, 16, 8, 64] + [0] * 23
        g.tod, g.tod_run = 0.25, False                 # вечный полдень
        now = time.time()
        for dt_, nick, msg in ((50, "Steve", "Привет! Это тестовый чат."), (30, "Alex", "Строим дом у реки?"),
                               (12, "Steve", "Да, я возьму доски."), (4, "Alex", "/help — список команд")):
            g.chat_messages.append((now - dt_, nick, msg))
        LOG.info("Предпросмотр интерфейса готов. Выберите сцену в редакторе.")
        LOG.warning("Это тестовое предупреждение для консоли")
        LOG.error("Это тестовая ошибка для консоли")

    # ------------------------------------------------------------ команды из редактора
    def poll(self):
        now = time.perf_counter()
        if now < self._next:
            return
        self._next = now + 0.3
        try:
            with open(CMD, "r", encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(d, dict) or d.get("seq") == self.seq:
            return
        self.seq = d.get("seq")
        self.apply(d)

    def apply(self, d):
        scene = d.get("scene")
        if scene in WORLD_SCENES and not self.in_world():
            self._pending = d                           # покажем сразу после загрузки мира
            self._enter_world()
            return
        if scene:
            try:
                self.show(scene)
            except Exception:
                LOG.exception("Не удалось показать сцену %s", scene)
        if d.get("capture"):
            self._cap = "auto"

    def show(self, scene):
        g = self.g
        if scene == "menu":
            g.set_state("menu")
        elif scene == "worlds":
            g.set_state("menu")
            g.refresh_world_list()
            g.menu_page = "worlds"
        elif scene == "create_world":
            g.set_state("menu")
            g.world_form, g.world_focus, g.world_type = {"name": "Новый мир", "seed": ""}, "name", "beautiful"
            g.menu_page = "create_world"
        elif scene == "multi":
            g.set_state("multi")
        elif scene == "connecting":
            g.conn_text, g.conn_status = "Подключение к 127.0.0.1:25565", "Загрузка модов"
            g.mods_total, g.mods_got = 12, 5
            g._conn_t0 = time.time() + 1e9              # чтобы 15-секундный тайм-аут не сработал
            g.set_state("connecting")
        elif scene == "settings":
            g.set_state("pause")
            g.menu_page = "settings"
        elif scene == "pause":
            g.set_state("pause")
        elif scene == "inv":
            g.set_state("inv")
        elif scene == "play":
            g.set_state("play")
        elif scene == "chat":
            g.set_state("play")
            g.open_chat("Привет, мир!")
        elif scene == "console":
            g.open_console()

    # ------------------------------------------------------------ снимок фона
    def capture_if_requested(self, fbw, fbh):
        """Вызывается из on_draw ПЕРЕД рисованием интерфейса: сохраняет чистую картинку мира."""
        if not self._cap:
            return
        kind, self._cap = self._cap, None
        if kind not in BG:
            kind = "menu" if self.g.state in ("menu", "multi", "connecting") else "world"
        try:
            from PIL import Image
            data = self.g.ctx.screen.read(viewport=(0, 0, fbw, fbh), components=3, alignment=1)
            im = Image.frombytes("RGB", (fbw, fbh), data)
            flip = getattr(getattr(Image, "Transpose", Image), "FLIP_TOP_BOTTOM")
            im = im.transpose(flip)
            im.thumbnail((1280, 720))
            os.makedirs(DIR, exist_ok=True)
            tmp = BG[kind] + ".tmp"
            im.save(tmp, "PNG")
            os.replace(tmp, BG[kind])
        except Exception:
            LOG.exception("Не удалось сохранить фон для редактора")
