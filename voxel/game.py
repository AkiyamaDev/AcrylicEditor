"""Главное окно Acrylic: меню, одиночная и сетевая игра, состояния (игра / пауза / инвентарь / консоль / чат),
ввод, цикл обновления и отрисовка."""
import logging
from collections import deque
import math
import os
import queue
import random
import time

import moderngl
import numpy as np
import pyglet
from pyglet.window import key, mouse

from . import atmosphere, hud, menu
from .audio import Soundscape
from .sky import Sky
from .blocks import (AIR, WATER, LAVA, TORCH, REED, IS_PLANT, SOLID, ITEMS, NAMES,
                     DEFAULT_HOTBAR, block_by_name, WOOD, BIRCH, SPRUCE, WILLOW,
                     LEAVES, BIRCH_LEAVES, NEEDLES, WILLOW_LEAVES, DIRT, GRASS,
                     SAND, SNOW, MUD, PLANKS, STONE, BRICK, ICE, TUFT, POPPY,
                     DAISY, DRY_GRASS, FERN, DOOR, DOOR_TOP, DOOR_OPEN, DOOR_TOP_OPEN, DOOR_X, DOOR_TOP_X, DOOR_OPEN_X, DOOR_TOP_OPEN_X, BED, BED_HEAD)
from .config import CS, H, REACH, DAY_LENGTH, SEA_LEVEL, SEED, ROOT, RES, load_settings, save_settings
from .console import Console, setup_logging, CHAT
from .input import KeyState, NO_INPUT, center_cursor
from .net import NetClient, LanScanner
from .particles import ParticleSystem
from .player import Player
from .protocol import DEFAULT_PORT, PROTOCOL, valid_nick
from .remote import RemotePlayers, update_body_yaw
from .render import WorldRenderer
from .ui import UI
from .uilayout import LayoutManager
from . import editorlink
from .world import World
from .world_storage import WORLDS_DIR, create_world as create_saved_world, list_worlds, load_world as load_saved_world, save_world
from .viewmodel import ViewModel
from .drops import ItemDrops
from .fluids import FluidSimulation

LOG = logging.getLogger("pyvoxel")
HANDLED = pyglet.event.EVENT_HANDLED
MENU_STATES = ("menu", "multi", "connecting")           # экраны вне игры (на фоне — панорама мира)
FIELD_LIMITS = {"nick": 16, "ip": 40, "port": 5}
TREE_TRUNKS = {WOOD, BIRCH, SPRUCE, WILLOW}
TREE_LEAVES = {LEAVES, BIRCH_LEAVES, NEEDLES, WILLOW_LEAVES}
DOOR_BLOCKS = {DOOR, DOOR_TOP, DOOR_OPEN, DOOR_TOP_OPEN, DOOR_X, DOOR_TOP_X, DOOR_OPEN_X, DOOR_TOP_OPEN_X}
DOOR_TOP_BLOCKS = {DOOR_TOP, DOOR_TOP_OPEN, DOOR_TOP_X, DOOR_TOP_OPEN_X}
DOOR_TOGGLE = {DOOR: DOOR_OPEN, DOOR_TOP: DOOR_TOP_OPEN,
               DOOR_OPEN: DOOR, DOOR_TOP_OPEN: DOOR_TOP,
               DOOR_X: DOOR_OPEN_X, DOOR_TOP_X: DOOR_TOP_OPEN_X,
               DOOR_OPEN_X: DOOR_X, DOOR_TOP_OPEN_X: DOOR_TOP_X}


class CameraBasis:
    def __init__(self, forward, right, up):
        self._forward, self._right, self._up = forward, right, up

    def forward_vec(self):
        return self._forward

    def right_up(self):
        return self._right, self._up


def smoothstep(e0, e1, x):
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


def pick_config():
    for samples in (0,):
        try:
            tpl = pyglet.gl.Config(double_buffer=True, depth_size=24, major_version=3, minor_version=3,
                                   forward_compatible=True, sample_buffers=1 if samples else 0, samples=samples)
            return pyglet.display.get_display().get_default_screen().get_best_config(tpl)
        except pyglet.window.NoSuchConfigException:
            continue
    return None


class Game(pyglet.window.Window):
    def __init__(self):
        self.cfg = load_settings()
        kw = dict(width=max(800, min(3840, int(self.cfg.get("window_width", 1280)))),
                  height=max(600, min(2160, int(self.cfg.get("window_height", 720)))),
                  caption="Acrylic", resizable=True, vsync=False)
        conf = pick_config()
        if conf is not None:
            kw["config"] = conf
        super().__init__(**kw)
        try:
            self.set_vsync(False)
        except Exception:
            pass
        self._load_window_icon()                            # resources/icon.ico
        self._ed_free = False                               # True в режиме предпросмотра редактора (мышь не захватывается)
        self.switch_to()
        self.ctx = moderngl.create_context()

        self.console = Console()
        setup_logging(self.console)
        LOG.info("Acrylic запущен · GPU: %s", self.ctx.info.get("GL_RENDERER", "?"))
        LOG.info("Esc — пауза · E — инвентарь · Enter — чат · ` (Ё) или F2 — консоль")

        self.sp_world = World(SEED)                          # мир-панорама до загрузки сохранения
        self.active_world_dir = None
        self.active_world_name = ""
        self.worlds_dir = WORLDS_DIR
        self.world_entries = list_worlds(self.worlds_dir)
        self.world_scroll = 0
        self.world_form = {"name": "Новый мир", "seed": ""}
        self.world_focus = "name"
        self.world_type = "beautiful"
        self.world_error = ""
        self.world = self.sp_world
        self.rend = WorldRenderer(self.ctx, self.world, self.cfg["render_distance"])
        self.sky = Sky(self.ctx)
        self.particles = ParticleSystem(self.ctx, self.rend.atlas_tex)
        self.ui = UI(self.ctx, self.rend.atlas_tex)
        self.layouts = LayoutManager(self)                 # раскладки из layouts/ui.json (правятся editor.py)
        self.viewmodel = ViewModel(self.ctx, self.rend.atlas_tex, self.cfg.get("skin_path"))
        self.item_drops = ItemDrops(self.ctx, self.rend.atlas_tex)
        self.fluid_sim = FluidSimulation(self.world)
        self.sp_player = Player(self.world)
        self.player = self.sp_player
        self.pano = Player(self.world)                       # камера-панорама за главным меню
        self.pano.fly = True
        self.keys = KeyState(self)
        self.remote = RemotePlayers(self.ctx)

        # --- сеть
        self.lan = LanScanner()
        self.net = None
        self.net_ready = False
        self.my_id = None
        self.server_name, self.ping_ms = "", 0
        self.conn_text = self.conn_status = ""
        self.mods_total = self.mods_got = 0
        self._conn_t0 = 0.0
        self._net_t = self._ping_t = self._pos_t = 0.0
        self._last_pos = None
        self.mp = {"nick": str(self.cfg["nick"])[:16], "ip": str(self.cfg["last_ip"]), "port": str(self.cfg["last_port"])}
        self.settings_focus = ""
        self._backspace_active = False
        self._backspace_delay = 0.0
        self._backspace_target = ""
        self.mp_focus = "ip" if valid_nick(self.mp["nick"]) else "nick"
        self.mp_error, self.mp_sel, self.srv_scroll = "", None, 0
        self._click = (0.0, None)
        self.chat_input = ""
        self.chat_messages = deque(maxlen=100)  # (timestamp, nickname, message)
        self.chat_history = []
        self.chat_history_index = 0
        self.chat_scroll = 0

        # Survival starts with an empty toolbar and 27 empty backpack slots.
        self.hotbar = [AIR] * 9
        self.hotbar_counts = [0] * 9
        self.main_inventory = [AIR] * 27
        self.main_counts = [0] * 27
        self.gamemode = "survival"
        self.sel, self.sel_changed = 0, time.time()
        self.camera_mode = 0                  # 0 first-person, 1 rear, 2 front
        self._breaking = False
        self._break_target = None
        self._break_progress = 0.0
        self.hand_swing = 0.0
        self._autosave_timer = 0.0
        self._damage_timer = 0.0
        self._attack_cooldown = 0.0
        self._creative_break_cd = 0.0     # короткая задержка между блоками в креативе
        self._leaf_decay = []             # [секунд до отмирания, (x, y, z)] — листва без ствола
        self._loading_chunks = False
        self._loading_progress = 0.0
        self._loading_started = 0.0
        self._loading_required = set()
        # Simulation and chunk streaming run at bounded rates while rendering remains uncapped.
        self._chunk_timer = 1.0 / 30.0
        self._physics_accumulator = 0.0
        self._world_accumulator = 0.0
        self._sound_timer = 1.0 / 30.0
        self._climate_cache_key = None
        self._weather_visibility_timer = 0.0
        self._weather_visible = True
        self._is_underground = False
        self.climate = None
        self._climate_target = None
        self.state, self.menu_page, self.inv_tab = "menu", "main", 0
        self.hover_item = None
        self.mouse = (self.width / 2, self.height / 2)
        self.skip_motion = 0
        self._swallow = None
        self.target = None
        self._cam, self._mvp = np.zeros(3), np.eye(4)

        self.weather_override = None
        self.day = 0
        # Погода живёт по отдельным реальным секундам и не зависит от длины суток.
        self.weather_time = 0.0
        self._sp_tod = (0, 0.055, True)                          # время одиночного мира (0 рассвет, .25 полдень, .5 закат, .75 полночь)
        self.tod, self.tod_run = 0.48, True                 # в меню — тёплый вечер
        self.daylight = 1.0
        self.sky_color = np.array([0.53, 0.78, 0.97])
        self.show_hud, self.hud_lines = True, []
        self.fps, self._frame_t, self._hud_timer = 999.0, time.perf_counter(), 0.0

        self.sound = Soundscape(self.cfg["volume"])
        self.update_climate()
        self.register_commands()
        self.set_state("menu")
        self.editorlink = editorlink.EditorLink(self) if editorlink.enabled() else None
        if self.editorlink:
            self.editorlink.start()
        # No interval-based frame limiter: updates follow the event loop and
        # physics uses bounded substeps for stability on fast and slow PCs.
        pyglet.clock.schedule(self.update)

    def _load_window_icon(self):
        """Иконка окна из resources/icon.ico. pyglet не всегда читает .ico, поэтому декодируем через Pillow
        (все размеры 16–256 px, система сама выберет подходящий)."""
        path = os.path.join(RES, "resources", "icon.ico")
        icons = []
        try:
            from PIL import Image
            with Image.open(path) as ico:
                sizes = sorted(ico.info.get("sizes") or [ico.size])
                for size in sizes:
                    if not 16 <= size[0] <= 256:
                        continue
                    try:
                        ico.size = size
                        ico.load()
                        frame = ico.convert("RGBA")
                        icons.append(pyglet.image.ImageData(frame.width, frame.height, "RGBA", frame.tobytes(),
                                                            pitch=-frame.width * 4))
                    except Exception:
                        continue
        except Exception:
            icons = []
        try:
            if icons:
                self.set_icon(*icons)
            else:
                self.set_icon(pyglet.image.load(path))
        except Exception:                                   # иконка необязательна
            LOG.warning("Не удалось установить иконку окна из %s", path)

    # ------------------------------------------------------------ состояния
    def set_state(self, st, center=True):
        self.state = st
        if st != "play":
            self._backspace_active = False
            self._breaking = False
            self._break_target = None
            self._break_progress = 0.0
        if st in MENU_STATES:
            self.camera_mode = 0
        play = st == "play"
        self._step_distance = 0.0
        self.update_sound(0)
        free = getattr(self, "_ed_free", False)
        self.set_exclusive_mouse(play and not free)
        self.set_mouse_visible(not play or free)
        if play:
            self.skip_motion = 3                           # гасим скачок мыши при захвате
        elif center:
            center_cursor(self)                            # курсор появляется ровно на прицеле
            self.mouse = (self.width / 2, self.height / 2)
        if st in ("pause", "menu"):
            self.menu_page = "main"
        if st == "multi":
            self.lan.start()
        elif self.lan.active:
            self.lan.stop()

    def open_console(self, swallow=None):
        self._swallow = swallow
        self.set_state("console")

    def open_chat(self, prefill="", swallow=None):
        self._swallow = swallow
        self.chat_input = prefill
        self.chat_history_index = len(self.chat_history)
        self.chat_scroll = 0
        self.set_state("chat")

    def select(self, i):
        self.sel = i % 9
        self.sel_changed = time.time()

    def cam_player(self):
        return self.pano if self.state in MENU_STATES else self.player

    # ------------------------------------------------------------ миры, меню
    def switch_world(self, world, player):
        self.world, self.player = world, player
        self.rend.set_world(world)
        self.fluid_sim.set_world(world)
        self.item_drops.clear()
        self.pano = Player(world)
        self.pano.fly = True
        self.target = None
        self._climate_cache_key = None

    def begin_chunk_loading(self):
        """Show a lightweight loading overlay while the spawn area is meshed asynchronously."""
        cx, cz = math.floor(self.player.pos[0]) >> 4, math.floor(self.player.pos[2]) >> 4
        self._loading_required = {(cx + dx, cz + dz) for dx in (-1, 0, 1) for dz in (-1, 0, 1)}
        self._loading_progress = 0.0
        self._loading_started = time.perf_counter()
        self._loading_chunks = True
        self._physics_accumulator = 0.0
        self._world_accumulator = 0.0
        self._chunk_timer = 1.0 / 30.0

    def refresh_world_list(self):
        self.world_entries = list_worlds(self.worlds_dir)
        self.world_scroll = max(0, min(self.world_scroll, max(0, len(self.world_entries) - 5)))

    def show_menu(self, page="menu"):
        # Игровое время сохраняется как есть; меню просто ставит симуляцию на паузу.
        self.set_state(page)

    def _apply_loaded_world(self, world, data, meta):
        player = Player(world)
        saved_player = data.get("player") or {}
        pos = saved_player.get("pos")
        if isinstance(pos, list) and len(pos) == 3:
            try:
                values = [float(v) for v in pos]
                if all(math.isfinite(v) for v in values):
                    player.pos[:] = values
                    player.spawn_pos = player.pos.copy()
            except (TypeError, ValueError, OverflowError):
                pass
        try:
            player.yaw = float(saved_player.get("yaw", player.yaw))
            player.pitch = max(math.radians(-89), min(math.radians(89), float(saved_player.get("pitch", player.pitch))))
        except (TypeError, ValueError, OverflowError):
            pass
        player.fly = False
        hotbar = data.get("hotbar")
        if isinstance(hotbar, list) and len(hotbar) == 9:
            try:
                self.hotbar = [int(v) if 0 <= int(v) < len(NAMES) else DEFAULT_HOTBAR[i]
                               for i, v in enumerate(hotbar)]
            except (TypeError, ValueError, OverflowError):
                self.hotbar = list(DEFAULT_HOTBAR)
        else:
            self.hotbar = [AIR] * 9
        counts = data.get("hotbar_counts")
        if isinstance(counts, list) and len(counts) == 9:
            try:
                self.hotbar_counts = [max(0, min(64, int(v))) for v in counts]
            except (TypeError, ValueError, OverflowError):
                self.hotbar_counts = [0] * 9
        else:
            self.hotbar_counts = [0] * 9
        bag = data.get("main_inventory")
        bag_counts = data.get("main_counts")
        self.main_inventory = [AIR] * 27
        self.main_counts = [0] * 27
        if isinstance(bag, list) and len(bag) == 27:
            for i, value in enumerate(bag):
                try:
                    block = int(value)
                    self.main_inventory[i] = block if 0 <= block < len(NAMES) else AIR
                except (TypeError, ValueError, OverflowError):
                    pass
        if isinstance(bag_counts, list) and len(bag_counts) == 27:
            for i, value in enumerate(bag_counts):
                try:
                    self.main_counts[i] = max(0, min(64, int(value)))
                except (TypeError, ValueError, OverflowError):
                    pass
        for i, count in enumerate(self.main_counts):
            if count <= 0:
                self.main_inventory[i] = AIR
        self.gamemode = str(data.get("gamemode", "survival"))
        if self.gamemode not in ("survival", "creative"):
            self.gamemode = "survival"
        if self.gamemode == "survival":
            # Older world saves had decorative starter icons with zero count.
            # Keep only real stacks; a fresh survival inventory is genuinely empty.
            for i, count in enumerate(self.hotbar_counts):
                if count <= 0:
                    self.hotbar[i] = AIR
        player.fly = self.gamemode == "creative" and bool(saved_player.get("fly", False))
        try:
            player.health = max(0.0, min(player.max_health, float(saved_player.get("health", player.max_health))))
        except (TypeError, ValueError, OverflowError):
            player.health = player.max_health
        self.sel = max(0, min(8, int(data.get("selected", 0))))
        self.sel_changed = time.time()
        self.day = max(0, int(data.get("day", 0)))
        self.tod = float(data.get("tod", 0.055)) % 1.0
        self.tod_run = bool(data.get("run", True))
        try:
            self.weather_time = max(0.0, float(data.get("weather_time", 0.0)))
        except (TypeError, ValueError, OverflowError):
            self.weather_time = 0.0
        self.weather_override = None
        self.active_world_dir = meta["path"]
        self.active_world_name = meta["name"]
        self.sp_world, self.sp_player = world, player
        self.switch_world(world, player)
        self.item_drops.load(data.get("drops", []))
        for x, y, z, block in data.get("mods", []):
            if block in (WATER, LAVA):
                self.fluid_sim.activate(x, y, z, block)
        self.set_state("play")
        self.begin_chunk_loading()
        self.update_climate(force=True)
        LOG.info("Загружен мир «%s» · seed %s · %s", meta["name"], meta["seed"], meta["type"])

    def start_singleplayer(self, entry=None):
        if entry is None:
            self.refresh_world_list()
            self.menu_page = "worlds"
            return
        try:
            world, data, meta = load_saved_world(entry["path"])
            self._apply_loaded_world(world, data, meta)
        except Exception as exc:
            self.world_error = f"Не удалось загрузить мир: {exc}"
            LOG.exception("Не удалось загрузить мир %s", entry.get("name", "?"))

    def create_singleplayer_world(self):
        name = self.world_form["name"].strip() or "Новый мир"
        seed_text = self.world_form["seed"].strip()
        try:
            seed = int(seed_text) if seed_text else None
            if seed is not None and not -(2**31) <= seed <= 2**32 - 1:
                raise ValueError("Seed должен быть в диапазоне от -2147483648 до 4294967295")
            world, meta = create_saved_world(name, self.world_type, seed, root=self.worlds_dir)
            player = Player(world)
            self.active_world_dir, self.active_world_name = meta["path"], meta["name"]
            self.sp_world, self.sp_player = world, player
            self.day, self.tod, self.tod_run = 0, 0.055, True
            self.weather_time, self.weather_override = 0.0, None
            self.hotbar, self.hotbar_counts, self.sel = [AIR] * 9, [0] * 9, 0
            self.main_inventory, self.main_counts = [AIR] * 27, [0] * 27
            self.gamemode = "survival"
            self.item_drops.clear()
            self.switch_world(world, player)
            save_world(self.active_world_dir, self.active_world_name, world, day=self.day, tod=self.tod,
                       tod_run=self.tod_run, weather_time=self.weather_time, player=player,
                       hotbar=self.hotbar, hotbar_counts=self.hotbar_counts,
                       main_inventory=self.main_inventory, main_counts=self.main_counts,
                       drops=self.item_drops.serialize(), gamemode=self.gamemode, selected=self.sel)
            self.refresh_world_list()
            self.world_error = ""
            self.set_state("play")
            self.begin_chunk_loading()
            self.update_climate(force=True)
            LOG.info("Создан мир «%s» · %s · seed %s", meta["name"], meta["type"], meta["seed"])
        except (OSError, ValueError, TypeError) as exc:
            self.world_error = str(exc)[:120]
            LOG.error("Не удалось создать мир: %s", exc)

    def save_active_world(self):
        if not self.active_world_dir or self.net is not None:
            return False
        try:
            save_world(self.active_world_dir, self.active_world_name, self.world,
                       day=self.day, tod=self.tod, tod_run=self.tod_run,
                       weather_time=self.weather_time, player=self.player,
                       hotbar=self.hotbar, hotbar_counts=self.hotbar_counts,
                       main_inventory=self.main_inventory, main_counts=self.main_counts,
                       drops=self.item_drops.serialize(), gamemode=self.gamemode, selected=self.sel)
            return True
        except Exception:
            LOG.exception("Не удалось сохранить мир «%s»", self.active_world_name)
            return False

    def leave_game(self):
        """Из паузы в главное меню (в сети — с отключением от сервера)."""
        if self.net is not None:
            self.disconnect()
        else:
            self.save_active_world()
            self._sp_tod = (self.day, self.tod, self.tod_run)
            self.show_menu()

    def update_panorama(self, dt):
        pn = self.pano
        pn.pos[:] = (8.5, max(self.world.surface_y(8, 8), SEA_LEVEL) + 18.0, 8.5)
        pn.yaw += dt * 0.045
        pn.pitch = math.radians(-12)

    # ------------------------------------------------------------ сеть
    def connect_to(self):
        nick, ip, port_s = self.mp["nick"].strip(), self.mp["ip"].strip(), self.mp["port"].strip()
        if ":" in ip:                                       # «адрес:порт» в поле IP
            ip, _, port_s = ip.rpartition(":")
        try:
            port = int(port_s or DEFAULT_PORT)
        except ValueError:
            port = 0
        if not valid_nick(nick):
            self.mp_error, self.mp_focus = "Ник: 2–16 символов — буквы, цифры и _", "nick"
            return
        if not ip:
            self.mp_error, self.mp_focus = "Введите IP-адрес сервера", "ip"
            return
        if not 1 <= port <= 65535:
            self.mp_error, self.mp_focus = "Порт должен быть числом от 1 до 65535", "port"
            return
        self.cfg.update(nick=nick, last_ip=ip, last_port=str(port))
        save_settings(self.cfg)
        self.mp.update(nick=nick, ip=ip, port=str(port))
        self.mp_error = ""
        # Сохраняем локальный мир до ухода на сервер. Серверное время/позиция
        # никогда не должны попасть в одиночное сохранение.
        self.save_active_world()
        if self.net is not None:
            self.net.close()
        self.net, self.net_ready = NetClient(), False
        self.net.connect(ip, port, nick, self.viewmodel.skin_png_b64, self.viewmodel.skin_legacy)
        self.conn_text, self.conn_status = f"{ip}:{port}", "Соединение"
        self.mods_total = self.mods_got = 0
        self._conn_t0 = time.time()
        LOG.info("Подключение к %s:%d как %s", ip, port, nick)
        self.set_state("connecting")

    def disconnect(self, reason=""):
        """Закрывает соединение и возвращает в меню; при reason — на экран «Сетевая игра» с сообщением."""
        if self.net is not None:
            self.net.close()
        self.net, self.net_ready, self.my_id = None, False, None
        self.remote.clear()
        # Восстанавливаем одиночный мир с диска: multiplayer мог заменить
        # self.world, self.player, day/tod и погодный таймер серверными данными.
        restored = False
        if self.active_world_dir:
            try:
                world, data, meta = load_saved_world(self.active_world_dir)
                self._apply_loaded_world(world, data, meta)
                restored = True
            except Exception:
                LOG.exception("Не удалось восстановить одиночный мир после отключения")
        if not restored:
            self.switch_world(self.sp_world, self.sp_player)
        self.show_menu("multi" if reason else "menu")
        if reason:
            self.mp_error = reason
            LOG.warning(reason)
        else:
            LOG.info("Отключено от сервера")

    def poll_net(self):
        net = self.net
        if net is None:
            return
        if self.state == "connecting" and time.time() - self._conn_t0 > 15:
            self.disconnect("Сервер не ответил за 15 секунд — это точно сервер Acrylic?")
            return
        for _ in range(500):
            try:
                m = net.q.get_nowait()
            except queue.Empty:
                break
            try:
                self.handle_net(m)
            except Exception:                               # кривой пакет не должен ронять игру
                LOG.exception("Ошибка обработки пакета %s", m.get("t"))
            if self.net is not net:
                break

    def handle_net(self, m):
        t = m["t"]
        if t == "welcome":
            # Сетевые миры по умолчанию работают в выживании: состояние полёта
            # из последнего одиночного мира не должно переноситься на сервер.
            self.gamemode = "survival"
            world = World(int(m["seed"]), int(m["generator"]))
            self.day = int(m["day"])
            p = Player(world)
            p.pos[:] = m["spawn"]
            p.spawn_pos = p.pos.copy()
            self.switch_world(world, p)
            self.player.fly = False
            self.my_id, self.server_name = m["id"], str(m.get("name", ""))
            self.tod, self.tod_run = float(m.get("tod", 0.25)), bool(m.get("run", True))
            self.weather_time = max(0.0, float(m.get("weather_time", 0.0)))
            self.remote.clear()
            for o in m.get("players", []):
                self.remote.add(o["id"], o["nick"], o["p"], o.get("yaw", 0), o.get("pitch", 0),
                                o.get("skin", ""), o.get("skin_legacy", False))
            self.mods_total, self.mods_got = int(m.get("mods", 0)), 0
            self.conn_status = "Загрузка мира"
        elif t == "mods":
            for x, y, z, b in m["d"]:
                self.world.set_block(x, y, z, b)                # до старта игры меши ещё не строились
            self.mods_got += len(m["d"])
        elif t == "ready":
            self.net_ready = True
            self._last_pos = None
            LOG.info("Вы подключились к «%s» (игроков онлайн: %d)", self.server_name, len(self.remote.players) + 1)
            self.set_state("play")
        elif t == "join":
            self.remote.add(m["id"], m["nick"], m["p"], m.get("yaw", 0), m.get("pitch", 0),
                            m.get("skin", ""), m.get("skin_legacy", False))
            LOG.info("%s вошёл в игру", m["nick"])
        elif t == "skin":
            self.remote.set_skin(int(m.get("id", -1)), m.get("skin", ""), m.get("skin_legacy", False))
        elif t == "damage":
            target = int(m.get("target", -1))
            health = max(0.0, min(20.0, float(m.get("health", 20.0))))
            if target == self.my_id:
                self.player.health = health
                self.hud_lines.append((time.time(), "damage", "Получен удар!"))
                if health <= 0.0:
                    self.player.health = self.player.max_health
                    self.player.respawn()
            else:
                remote = self.remote.players.get(target)
                if remote is not None:
                    remote.health = health
                    remote.hit_flash = 0.22
                    if m.get("respawn") and isinstance(m.get("p"), list):
                        self.remote.set_state(target, m["p"], remote.yaw, remote.pitch)
        elif t == "leave":
            self.remote.remove(m["id"])
            LOG.info("%s вышел из игры", m["nick"])
        elif t == "state":
            for row in m["d"]:
                pid, x, y, z, yaw, pitch = row[:6]
                sneak, held, swing = (row[6:9] + [0.0, 0, 0.0])[:3] if len(row) > 6 else (0.0, 0, 0.0)
                self.remote.set_state(pid, (x, y, z), yaw, pitch, sneak, held, swing)
        elif t == "blocks":
            self.apply_remote_blocks(m["d"])
        elif t == "drop":
            try:
                self.item_drops.spawn(int(m["block"]), m["pos"], 1, velocity=m.get("vel"))
            except (ValueError, TypeError, KeyError):
                pass
        elif t == "chat":
            nick, message = str(m.get("nick", "Игрок"))[:16], str(m.get("m", ""))[:200]
            self.chat_messages.append((time.time(), nick, message))
            LOG.log(CHAT, "<%s> %s", nick, message)
        elif t == "sys":
            LOG.info("%s", m["m"])
        elif t == "time":
            self.day = int(m["day"])
            self.tod, self.tod_run = float(m["tod"]), bool(m["run"])
            self.weather_time = max(0.0, float(m.get("weather_time", self.weather_time)))
        elif t == "tp":
            self.player.pos[:] = m["p"]
            self.player.vel[:] = 0
        elif t == "pong":
            self.ping_ms = int((time.time() - float(m["n"])) * 1000)
        elif t == "kick":
            self.disconnect("Отключено сервером: " + str(m.get("reason", "")))
        elif t == "_fail":
            self.disconnect("Не удалось подключиться: " + m["reason"])
        elif t == "_closed":
            self.disconnect("Соединение потеряно: " + m["reason"])

    def apply_remote_blocks(self, items):
        changes, bursts = [], 0
        for x, y, z, b in items:
            old = self.world.get_block(x, y, z)
            if old == b:
                continue
            changes.append((x, y, z, b))
            if b == AIR and old not in (AIR, WATER) and self.cfg["particles"] and bursts < 30:
                bursts += 1
                self.particles.burst(self.world, x, y, z, old, 14, self.daylight)
        if changes:
            self.rend.edit_blocks(changes)

    def send_net_state(self, dt):
        net = self.net
        if net is None or not self.net_ready:
            return
        self._net_t += dt
        self._pos_t += dt
        self._ping_t += dt
        p = self.player
        if self._net_t >= 0.05:                              # 20 раз в секунду, в покое — раз в полсекунды
            self._net_t = 0.0
            cur = (round(p.pos[0], 2), round(p.pos[1], 2), round(p.pos[2], 2), round(p.yaw, 3), round(p.pitch, 3))
            if cur != self._last_pos or self._pos_t >= 0.5:
                self._last_pos, self._pos_t = cur, 0.0
                net.send({"t": "pos", "p": list(cur[:3]), "yaw": cur[3], "pitch": cur[4],
                          "sneak": float(p.sneak_blend),
                          "held": int(self.hotbar[self.sel]) if self.hotbar[self.sel] else 0,
                          "swing": float(self.hand_swing)})
        if self._ping_t >= 2.0:
            self._ping_t = 0.0
            net.send({"t": "ping", "n": time.time()})

    def send_chat(self, text):
        text = text.strip()
        if not text:
            return
        if text.startswith("/"):
            self.console.execute(text)
        elif self.net_ready:
            self.net.send({"t": "chat", "m": text})
        else:
            nick = str(self.mp["nick"] or "Игрок")[:16]
            self.chat_messages.append((time.time(), nick, text[:200]))
            LOG.log(CHAT, "<%s> %s", nick, text)
        if not text.startswith("/"):
            if not self.chat_history or self.chat_history[-1] != text:
                self.chat_history.append(text[:200])
            self.chat_history_index = len(self.chat_history)

    # ------------------------------------------------------------ обновление
    def update(self, dt):
        # Rendering is uncapped; simulation uses bounded fixed steps so 300+ FPS
        # does not multiply Python physics/collision work hundreds of times per second.
        dt = min(max(float(dt), 0.0), 0.1)
        if self._backspace_active:
            self._backspace_delay -= dt
            while self._backspace_delay <= 0.0:
                self._delete_input_char()
                self._backspace_delay += 0.035
        self.poll_net()
        st = self.state
        menu_open = st in MENU_STATES
        if menu_open:
            self.update_panorama(dt)
            if st == "multi":
                self.lan.poll()
        p = self.player
        if st == "play":
            p.view_bob_enabled = bool(self.cfg.get("view_bob", True))
            self.viewmodel.update(p, dt)
        self._weather_visibility_timer -= dt
        if self._weather_visibility_timer <= 0.0:
            self._weather_visibility_timer = 0.25
            eye = p.eye()
            wx, wy, wz = (math.floor(float(v)) for v in eye)
            try:
                self._is_underground = self.world.is_underground(wx, wy, wz, depth=3)
            except Exception:
                self._is_underground = False
            self._weather_visible = not self._is_underground
        paused = menu_open or (st == "pause" and self.net is None)
        if not paused:
            self.weather_time += dt
        else:
            self._physics_accumulator = 0.0
            self._world_accumulator = 0.0
        if not paused and self.tod_run:
            cycle = self.tod + dt / DAY_LENGTH
            self.day += int(cycle)
            self.tod = cycle % 1.0
        self.update_climate()
        self._blend_climate(dt)
        self.hand_swing *= math.exp(-dt * 7.5)
        self._attack_cooldown = max(0.0, self._attack_cooldown - dt)
        if self.state == "play" and self.net is None and self.active_world_dir:
            self._autosave_timer += dt
            if self._autosave_timer >= 60.0:
                self._autosave_timer = 0.0
                self.save_active_world()

        # Soundscape interpolation is enough at 30 Hz; no need to query sky exposure every frame.
        self._sound_timer += dt
        if self._sound_timer >= 1.0 / 30.0:
            sound_dt, self._sound_timer = self._sound_timer, 0.0
            audible = self.update_sound(sound_dt)
        else:
            audible = self.state == "play" and self.cfg["volume"] > 0

        cam = self.pano.pos if menu_open else p.pos
        self._chunk_timer += dt
        if self._chunk_timer >= 1.0 / 30.0:
            self._chunk_timer %= 1.0 / 30.0
            self.rend.update_chunks(cam, None if menu_open else p.forward_vec())
        self.rend.poll_meshes(cam)                  # каждый кадр, но с бюджетом по времени (раньше — 30 раз/с, и готовые чанки ждали)
        if self._loading_chunks:
            ready = sum(1 for key in self._loading_required if key in self.rend.meshes)
            self._loading_progress = ready / max(1, len(self._loading_required))
            center = (math.floor(p.pos[0]) >> 4, math.floor(p.pos[2]) >> 4)
            elapsed = time.perf_counter() - self._loading_started
            if center in self.rend.meshes and (ready >= len(self._loading_required) or elapsed > 8.0):
                self._loading_chunks = False
                LOG.info("Стартовая область загружена · %d/9 чанков", ready)

        if not paused and not self._loading_chunks:
            chunk_key = (math.floor(p.pos[0]) >> 4, math.floor(p.pos[2]) >> 4)
            if chunk_key in self.rend.meshes:
                self._physics_accumulator += dt
                physics_step = 1.0 / 90.0
                steps = min(9, int(self._physics_accumulator / physics_step))
                inp = self.keys.movement() if self.state == "play" else NO_INPUT
                for _ in range(steps):
                    x, _, z = p.pos
                    vy, grounded = p.vel[1], p.on_ground
                    p.physics_step(physics_step, inp)
                    if audible and not p.fly:
                        self.movement_sound(x, z, vy, grounded)
                self._physics_accumulator -= steps * physics_step
            else:
                self._physics_accumulator = 0.0

            if self.state == "play":
                self._update_breaking(dt)
                self._update_leaf_decay(dt)
                if self._breaking:
                    self.hand_swing = max(self.hand_swing, 0.30 + 0.62 * abs(math.sin(time.perf_counter() * 9.5)))
            if p.pos[1] < -30:
                LOG.warning("Упал в бездну — возврат на точку спавна")
                p.respawn()

            # Particles, fluids, item drops and remote interpolation are fixed at 60 Hz.
            self._world_accumulator += dt
            world_step = 1.0 / 60.0
            world_steps = min(6, int(self._world_accumulator / world_step))
            for _ in range(world_steps):
                self.particles.update(world_step, self.world)
                if self.net is None:
                    self.fluid_sim.update(world_step, self.edit, budget=24)
                if self.state == "play" and self.gamemode == "survival":
                    self.item_drops.update(world_step, self.world, p.pos, self.collect_drop)
                if self.net is not None:
                    self.remote.update(world_step)
            self._world_accumulator -= world_steps * world_step
        if not paused and not self._loading_chunks and self.state == "play" and self.gamemode == "survival":
            px, py, pz = (math.floor(v) for v in self.player.pos)
            in_lava = any(self.world.get_block(px, py + dy, pz) == LAVA for dy in (0, 1))
            if in_lava:
                self._damage_timer += dt
                if self._damage_timer >= 0.6:
                    self._damage_timer = 0.0
                    self.player.health = max(0.0, self.player.health - 2.0)
                    if self.player.health <= 0.0:
                        self.player.respawn()
                        self.player.health = self.player.max_health
                        LOG.warning("Вы погибли в лаве и возродились")
            else:
                self._damage_timer = 0.0
        if self.net is not None:
            self.send_net_state(dt)
        self._hud_timer += dt
        if self._hud_timer > 0.2:
            self._hud_timer = 0.0
            self.refresh_hud()
    def update_sound(self, dt):
        active = self.state == "play" and self.cfg["volume"] > 0
        sheltered = active and not self.world.sky_exposed(*(math.floor(v) for v in self.player.eye()))
        self.sound.update(dt, self._biome_weights, self.climate, sheltered, active=active)
        return active

    def movement_sound(self, old_x, old_z, old_vy, was_grounded):
        p = self.player
        x, y, z = p.pos
        ix, iz = math.floor(x), math.floor(z)
        wet = self.world.get_block(ix, math.floor(y + .5), iz) == WATER
        if not (wet or p.on_ground):
            return
        landed = p.on_ground and not was_grounded and old_vy < -2.0
        self._step_distance += math.hypot(x - old_x, z - old_z)
        if landed or self._step_distance >= 1.8:
            surface = WATER if wet else self.world.get_block(ix, math.floor(y - .01), iz)
            self.sound.event("land" if landed else "step", surface)
            self._step_distance = 0.0

    def update_climate(self, force=False):
        pos = self.cam_player().pos
        x, z = round(float(pos[0]), 1), round(float(pos[2]), 1)
        time_step = int((self.tod % 1.0) * 480.0)
        cache_key = (x, z, self.day, time_step, int(self.weather_time * 4),
                     self.weather_override, self.world.seed, self.world.generator)
        if not force and cache_key == self._climate_cache_key:
            return
        self._climate_cache_key = cache_key
        weights = self.world.biome_weights(x, z)
        self._biome_weights = weights
        target = atmosphere.sample(self.world.seed, self.day, self.tod, weights,
                                   weather_time=self.weather_time)
        names = ("Луг", "Снежная тайга", "Болото", "Пустыня")
        ranked = sorted(range(4), key=weights.__getitem__, reverse=True)
        first, second = ranked[:2]
        self.biome_label = (f"{names[first]} / {names[second]}"
                            if weights[second] >= 0.22 else names[first])
        if self.weather_override:
            mode = self.weather_override
            target = target._replace(
                weather_name={"clear": "Ясно", "rain": "Дождь", "snow": "Снег"}[mode],
                rain=0.0 if mode != "rain" else 0.9,
                snow=0.0 if mode != "snow" else 0.9,
                cloud=0.12 if mode == "clear" else 0.92,
                haze=0.0)
        self._climate_target = target
        if self.climate is None or force:
            self.climate = target
        self.foliage = atmosphere.sample(self.world.seed, self.day, self.tod, 0,
                                         weather_time=self.weather_time)
        self.daylight = self.climate.daylight
        self.sky_color = np.asarray(self.climate.fog_color, dtype=np.float32)

    def _blend_climate(self, dt):
        target = getattr(self, "_climate_target", None)
        current = getattr(self, "climate", None)
        if target is None or current is None:
            return
        a = 1.0 - math.exp(-max(0.0, dt) * 1.65)
        def mix_value(old, new):
            return tuple(float(x + (y - x) * a) for x, y in zip(old, new))
        self.climate = current._replace(
            daylight=current.daylight + (target.daylight - current.daylight) * a,
            sun_dir=mix_value(current.sun_dir, target.sun_dir),
            moon_dir=mix_value(current.moon_dir, target.moon_dir),
            cloud=current.cloud + (target.cloud - current.cloud) * a,
            rain=current.rain + (target.rain - current.rain) * a,
            snow=current.snow + (target.snow - current.snow) * a,
            haze=current.haze + (target.haze - current.haze) * a,
            fog_color=mix_value(current.fog_color, target.fog_color),
            zenith_color=mix_value(current.zenith_color, target.zenith_color),
            time=target.time, pattern=target.pattern,
            season=target.season, season_name=target.season_name,
            weather_name=target.weather_name)
        self.daylight = self.climate.daylight
        self.sky_color = np.asarray(self.climate.fog_color, dtype=np.float32)
    def refresh_hud(self):
        x, y, z = self.player.pos
        hh, mm = int((self.tod * 24 + 6) % 24), int((self.tod * 24 * 60) % 60)
        self.hud_lines = [
            f"FPS {self.fps:4.0f}   XYZ {x:7.1f} {y:6.1f} {z:7.1f}   чанк {math.floor(x) >> 4}, {math.floor(z) >> 4}",
            f"чанков {len(self.world.chunks)}, мешей {len(self.rend.meshes)}, "
            f"очередь {len(self.rend.remesh) + len(self.rend.pending)}, дальность {self.rend.rd}, частиц {self.particles.n}",
            f"время {hh:02d}:{mm:02d}{' (стоп)' if not self.tod_run else ''}   {'полёт' if self.player.fly else 'ходьба'}"]
        biome_name = self.biome_label if self.world.generator in (2, 4, 5, 6) else "Старый мир"
        self.hud_lines.append(f"{biome_name} · {self.climate.season_name} · {self.climate.weather_name} · день {self.day + 1}")
        if self.net_ready:
            self.hud_lines.append(f"сервер «{self.server_name}» · игроков {len(self.remote.players) + 1} · пинг {self.ping_ms} мс")

    # ------------------------------------------------------------ действия с блоками
    def _tree_break_set(self, seed):
        """Find a connected trunk and its leaves using cached chunk arrays."""
        sx, sy, sz = seed
        chunks = {}

        def block_at(x, y, z):
            if y < 0 or y >= H:
                return AIR
            key = (x >> 4, z >> 4)
            chunk = chunks.get(key)
            if chunk is None:
                chunk = self.world.get_chunk(*key)
                chunks[key] = chunk
            return int(chunk.blocks[x & 15, y, z & 15])

        trunks = set()
        stack = [(sx, sy, sz)]
        bounds = (sx-4, sx+4, sy-8, sy+8, sz-4, sz+4)
        while stack and len(trunks) < 96:
            cell = stack.pop()
            if cell in trunks:
                continue
            x, y, z = cell
            if not (bounds[0] <= x <= bounds[1] and bounds[2] <= y <= bounds[3]
                    and bounds[4] <= z <= bounds[5]):
                continue
            if block_at(x, y, z) not in TREE_TRUNKS:
                continue
            trunks.add(cell)
            for dx, dy, dz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)):
                stack.append((x+dx, y+dy, z+dz))

        # Build a unique candidate set first. The old implementation queried the
        # same leaf cell once for every nearby log, which caused needless CPU spikes.
        candidates = set()
        for x, y, z in trunks:
            for dx in range(-4, 5):
                for dy in range(-3, 4):
                    for dz in range(-4, 5):
                        cell = (x+dx, y+dy, z+dz)
                        if cell not in trunks:
                            candidates.add(cell)
        leaves = {cell for cell in candidates if block_at(*cell) in TREE_LEAVES}
        return trunks | leaves

    def break_cells(self, cells, per=22):
        cells = list(cells)
        # Как в Майнкрафте: ломается только один блок ствола, дерево целиком не падает.
        # Листва без ствола рядом отмирает позже сама (см. _schedule_leaf_decay).
        trunk_broken_at = [c for c in cells if self.world.get_block(*c) in TREE_TRUNKS]
        changes, seen = [], set()
        first_material = AIR
        drops = []
        for x, y, z in cells:
            if (x, y, z) in seen or y <= 0 or y >= H:
                continue
            b = self.world.get_block(x, y, z)
            if b in (AIR, WATER, LAVA):
                continue
            # Two-cell door is removed as one item, whichever half was hit.
            if b in DOOR_BLOCKS:
                lower_y = y - 1 if b in DOOR_TOP_BLOCKS else y
                lower = (x, lower_y, z)
                upper = (x, lower_y + 1, z)
                for part in (lower, upper):
                    if part not in seen:
                        seen.add(part)
                        changes.append((*part, AIR))
                if self.gamemode == "survival":
                    drops.append((DOOR, (x + 0.5, lower_y + 0.35, z + 0.5)))
                continue
            # The bed is two horizontal cells: breaking either half drops one bed.
            if b in (BED, BED_HEAD):
                partner_id = BED_HEAD if b == BED else BED
                partner = next(((x + dx, y, z + dz)
                                for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))
                                if self.world.get_block(x + dx, y, z + dz) == partner_id), None)
                for part in ((x, y, z), partner):
                    if part is not None and part not in seen:
                        seen.add(part)
                        changes.append((*part, AIR))
                if self.gamemode == "survival":
                    drops.append((BED, (x + 0.5, y + 0.35, z + 0.5)))
                continue
            seen.add((x, y, z))
            if not changes:
                first_material = b
            changes.append((x, y, z, AIR))
            if self.cfg["particles"]:
                self.particles.burst(self.world, x, y, z, b, min(per, 10), self.daylight)
            if self.gamemode == "survival":
                # Every removed tree cube becomes its own gravity-driven, rotating item.
                drops.append((b, (x + 0.5, y + 0.35, z + 0.5)))
            yy = y + 1
            while yy < H and (x, yy, z) not in seen:
                above = self.world.get_block(x, yy, z)
                if above not in (TORCH,) and not IS_PLANT[above]:
                    break
                seen.add((x, yy, z))
                changes.append((x, yy, z, AIR))
                if self.cfg["particles"]:
                    self.particles.burst(self.world, x, yy, z, above, 5, self.daylight)
                if self.gamemode == "survival":
                    drops.append((above, (x + 0.5, yy + 0.35, z + 0.5)))
                yy += 1
        if changes:
            self.edit(changes)
            for block, pos in drops:
                self.item_drops.spawn(block, pos, 1)
            self.sound.event("break", first_material)
            LOG.debug("Сломано блоков: %d (первый: %s)", len(changes), changes[0][:3])
            for cell in trunk_broken_at:
                self._schedule_leaf_decay(cell)
        return len(changes)

    LEAF_DECAY_RADIUS = 4      # лист держится, если до ствола не дальше 4 шагов по листве (как в Майнкрафте)

    def _leaf_supported(self, start, cache):
        """True, если от листа можно дойти до ствола не более чем за LEAF_DECAY_RADIUS шагов через листву."""
        frontier, visited = [start], {start}
        for _ in range(self.LEAF_DECAY_RADIUS):
            nxt = []
            for x, y, z in frontier:
                for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                    cell = (x + dx, y + dy, z + dz)
                    if cell in visited:
                        continue
                    visited.add(cell)
                    b = cache.get(cell)
                    if b is None:
                        b = cache[cell] = self.world.get_block(*cell)
                    if b in TREE_TRUNKS:
                        return True
                    if b in TREE_LEAVES:
                        nxt.append(cell)
            frontier = nxt
            if not frontier:
                break
        return False

    def _schedule_leaf_decay(self, origin):
        """После слома ствола находит листву, потерявшую опору, и ставит её на постепенное отмирание."""
        ox, oy, oz = origin
        cache = {}
        queued = {cell for _, cell in self._leaf_decay}
        for dx in range(-5, 6):
            for dy in range(-5, 6):
                for dz in range(-5, 6):
                    cell = (ox + dx, oy + dy, oz + dz)
                    if cell in queued or not (0 < cell[1] < H):
                        continue
                    b = cache.get(cell)
                    if b is None:
                        b = cache[cell] = self.world.get_block(*cell)
                    if b in TREE_LEAVES and not self._leaf_supported(cell, cache):
                        self._leaf_decay.append([random.uniform(0.8, 9.0), cell])

    def _update_leaf_decay(self, dt):
        if not self._leaf_decay:
            return
        ready, waiting = [], []
        for item in self._leaf_decay:
            item[0] -= dt
            (ready if item[0] <= 0.0 else waiting).append(item)
        self._leaf_decay = waiting
        if not ready:
            return
        cache, changes = {}, []
        for _, cell in ready[:40]:               # не больше 40 листьев за кадр — без просадок FPS
            if self.world.get_block(*cell) in TREE_LEAVES and not self._leaf_supported(cell, cache):
                changes.append((*cell, AIR))
                if self.cfg["particles"]:
                    self.particles.burst(self.world, cell[0], cell[1], cell[2], self.world.get_block(*cell), 3, self.daylight)
        self._leaf_decay.extend(ready[40:])
        if changes:
            self.edit(changes)

    def _block_hardness(self, block):
        if block in (TUFT, POPPY, DAISY, REED, DRY_GRASS, FERN, TORCH):
            return 0.18
        if block in TREE_LEAVES:
            return 0.55
        if block in (DIRT, GRASS, SAND, SNOW, MUD):
            return 0.48
        if block in TREE_TRUNKS:
            return 1.9
        if block == PLANKS:
            return 0.95
        if block in (STONE, BRICK, ICE):
            return 1.35
        return 0.70

    def _ray_remote_target(self, reach=4.5):
        """Ray-vs-player AABB. Player hitboxes are 0.6 x 1.8 x 0.6 blocks."""
        if self.net is None or not self.remote.players:
            return None
        origin = np.asarray(self.player.eye(), dtype=float)
        direction = np.asarray(self.player.forward_vec(), dtype=float)
        best_id, best_t = None, float(reach)
        for pid, other in self.remote.players.items():
            pos = np.asarray(other.pos, dtype=float)
            lo = pos + np.array([-0.32, 0.05, -0.32])
            hi = pos + np.array([0.32, 1.82, 0.32])
            tmin, tmax = 0.0, best_t
            valid = True
            for axis in range(3):
                if abs(direction[axis]) < 1e-8:
                    if origin[axis] < lo[axis] or origin[axis] > hi[axis]:
                        valid = False
                        break
                else:
                    a = (lo[axis] - origin[axis]) / direction[axis]
                    b = (hi[axis] - origin[axis]) / direction[axis]
                    if a > b:
                        a, b = b, a
                    tmin, tmax = max(tmin, a), min(tmax, b)
                    if tmin > tmax:
                        valid = False
                        break
            if valid and 0.0 <= tmin < best_t:
                best_id, best_t = pid, tmin
        return (best_id, best_t) if best_id is not None else None

    CREATIVE_BREAK_DELAY = 0.18

    def _update_breaking(self, dt):
        self._creative_break_cd = max(0.0, self._creative_break_cd - max(0.0, dt))
        if not self._breaking or self.state != "play":
            return
        hit, _ = self.world.raycast(self.player.eye(), self.player.forward_vec(), REACH)
        block_distance = float(REACH)
        if hit is not None:
            eye = np.asarray(self.player.eye(), dtype=float)
            block_distance = float(np.linalg.norm(np.asarray(hit, dtype=float) + 0.5 - eye))
        target_hit = self._ray_remote_target()
        if target_hit is not None and target_hit[1] < block_distance:
            self._break_target, self._break_progress = None, 0.0
            if self._attack_cooldown <= 0.0 and self.net is not None:
                self.net.send({"t": "attack", "target": int(target_hit[0])})
                self._attack_cooldown = 0.48
                self.hand_swing = 1.0
            return
        if hit is None:
            self._break_target, self._break_progress = None, 0.0
            return
        block = self.world.get_block(*hit)
        if block in (AIR, WATER, LAVA):
            self._break_target, self._break_progress = None, 0.0
            return
        if hit != self._break_target:
            self._break_target, self._break_progress = hit, 0.0
        is_tree = block in TREE_TRUNKS or block in TREE_LEAVES
        if self.gamemode == "creative" and not is_tree:
            if self._creative_break_cd > 0.0:
                return
            self.break_cells([hit])
            self._creative_break_cd = self.CREATIVE_BREAK_DELAY
            self._break_target = None
            self._break_progress = 0.0
            return
        hardness = self._block_hardness(block)
        if self.gamemode == "creative":
            hardness *= 0.4          # в креативе деревья ломаются быстрее, но не мгновенно
        self._break_progress += max(0.0, dt) / hardness
        if self._break_progress >= 1.0:
            self.break_cells([hit])
            # Keep LMB held: the next update raycasts again and starts mining
            # the next block under the crosshair, just like continuous mining.
            self._break_progress = 0.0
            self._break_target = None

    @staticmethod
    def _add_to_slots(block, count, blocks, counts):
        """Fill matching stacks first, then empty slots; return the remainder."""
        remaining = max(0, int(count))
        for i, item in enumerate(blocks):
            if item == block and counts[i] < 64:
                amount = min(64 - counts[i], remaining)
                counts[i] += amount
                remaining -= amount
                if remaining <= 0:
                    return 0
        for i, item in enumerate(blocks):
            if item == AIR or counts[i] <= 0:
                amount = min(64, remaining)
                blocks[i] = int(block)
                counts[i] = amount
                remaining -= amount
                if remaining <= 0:
                    return 0
        return remaining

    def collect_drop(self, block, count):
        if self.gamemode != "survival":
            return count
        remaining = self._add_to_slots(block, count, self.hotbar, self.hotbar_counts)
        if remaining:
            remaining = self._add_to_slots(block, remaining, self.main_inventory, self.main_counts)
        return remaining

    def _inventory_count(self, block):
        return sum(c for b, c in zip(self.hotbar, self.hotbar_counts) if b == block) + \
               sum(c for b, c in zip(self.main_inventory, self.main_counts) if b == block)

    def _consume_inventory(self, requirements):
        """Remove a recipe's ingredients atomically from toolbar + backpack."""
        hotbar, hot_counts = list(self.hotbar), list(self.hotbar_counts)
        bag, bag_counts = list(self.main_inventory), list(self.main_counts)
        for block, needed in requirements:
            remaining = int(needed)
            for blocks, counts in ((hotbar, hot_counts), (bag, bag_counts)):
                for i, item in enumerate(blocks):
                    if item != block or counts[i] <= 0:
                        continue
                    used = min(counts[i], remaining)
                    counts[i] -= used
                    remaining -= used
                    if counts[i] <= 0:
                        counts[i], blocks[i] = 0, AIR
                    if remaining <= 0:
                        break
                if remaining <= 0:
                    break
            if remaining > 0:
                return False
        self.hotbar, self.hotbar_counts = hotbar, hot_counts
        self.main_inventory, self.main_counts = bag, bag_counts
        return True

    def craft(self, recipe_id):
        recipes = {
            "planks": ([(WOOD, 1)], PLANKS, 4),
            "brick": ([(STONE, 2)], BRICK, 1),
            "door": ([(PLANKS, 4)], DOOR, 1),
            "bed": ([(PLANKS, 3), (LEAVES, 2)], BED, 1),
        }
        recipe = recipes.get(str(recipe_id))
        if recipe is None:
            return False
        ingredients, output, amount = recipe
        if any(self._inventory_count(b) < n for b, n in ingredients):
            LOG.info("Не хватает материалов для рецепта")
            return False
        # Work on temporary lists so failed crafting never consumes ingredients.
        hotbar, hot_counts = list(self.hotbar), list(self.hotbar_counts)
        bag, bag_counts = list(self.main_inventory), list(self.main_counts)
        for block, needed in ingredients:
            remaining = int(needed)
            for blocks, counts in ((hotbar, hot_counts), (bag, bag_counts)):
                for i, item in enumerate(blocks):
                    if item != block or counts[i] <= 0:
                        continue
                    used = min(counts[i], remaining)
                    counts[i] -= used
                    remaining -= used
                    if counts[i] <= 0:
                        counts[i], blocks[i] = 0, AIR
                    if remaining <= 0:
                        break
                if remaining <= 0:
                    break
            if remaining > 0:
                return False
        remainder = self._add_to_slots(output, amount, hotbar, hot_counts)
        if remainder:
            remainder = self._add_to_slots(output, remainder, bag, bag_counts)
        if remainder:
            LOG.info("Нет свободного места в инвентаре")
            return False
        self.hotbar, self.hotbar_counts = hotbar, hot_counts
        self.main_inventory, self.main_counts = bag, bag_counts
        LOG.info("Создано: %s × %d", NAMES[output], amount)
        return True

    def drop_selected(self):
        if self.gamemode != "survival":
            return
        i, block = self.sel, self.hotbar[self.sel]
        if self.hotbar_counts[i] <= 0:
            return
        self.hotbar_counts[i] -= 1
        if self.hotbar_counts[i] <= 0:
            self.hotbar_counts[i] = 0
            self.hotbar[i] = AIR
        drop_pos = self.player.pos + np.array([0.0, 1.0, 0.0]) + self.player.forward_vec() * 0.8
        drop_vel = self.player.forward_vec() * 3.0 + np.array([0.0, 1.8, 0.0])
        self.item_drops.spawn(block, drop_pos, 1, velocity=drop_vel)
        if self.net is not None and self.net_ready:
            self.net.send({"t": "drop", "block": int(block), "pos": drop_pos.tolist(), "vel": drop_vel.tolist()})
        self.hand_swing = 0.6
    def edit(self, changes):
        """Apply a batch locally, activate nearby fluids and send it to the server."""
        self.rend.edit_blocks(changes)
        for x, y, z, block in changes:
            if block in (WATER, LAVA):
                self.fluid_sim.activate(x, y, z, block)
            elif block == AIR:
                self.fluid_sim.seed_near(x, y, z)
        if self.net is not None and self.net_ready:
            self.net.send({"t": "blocks", "d": [[x, y, z, b] for x, y, z, b in changes]})
    def place_block(self, cell, free=False):
        x, y, z = cell
        b = self.hotbar[self.sel]
        if not 0 <= y < H:
            return
        if self.gamemode == "survival" and not free and self.hotbar_counts[self.sel] <= 0:
            LOG.info("В выбранном слоте нет предметов")
            return
        cur = self.world.get_block(x, y, z)
        if b == DOOR:
            below = self.world.get_block(x, y - 1, z)
            above = self.world.get_block(x, y + 1, z)
            if (y + 1 >= H or cur != AIR or above != AIR or not SOLID[below]
                    or self.player.overlaps(x, y, z) or self.player.overlaps(x, y + 1, z)):
                return
            fx, fz = self.player.forward_vec()[0], self.player.forward_vec()[2]
            bottom_id, top_id = ((DOOR_X, DOOR_TOP_X) if abs(fx) >= abs(fz) else (DOOR, DOOR_TOP))
            self.edit([(x, y, z, bottom_id), (x, y + 1, z, top_id)])
            if self.gamemode == "survival" and not free:
                self.hotbar_counts[self.sel] = max(0, self.hotbar_counts[self.sel] - 1)
                if self.hotbar_counts[self.sel] == 0:
                    self.hotbar[self.sel] = AIR
            self.sound.event("place", DOOR)
            return
        if b == BED:
            # Place the foot and head halves along the player's horizontal facing.
            fx, fz = self.player.forward_vec()[0], self.player.forward_vec()[2]
            if abs(fx) >= abs(fz):
                dx, dz = (1 if fx >= 0 else -1), 0
            else:
                dx, dz = 0, (1 if fz >= 0 else -1)
            hx, hz = x + dx, z + dz
            below, head_below = self.world.get_block(x, y - 1, z), self.world.get_block(hx, y - 1, hz)
            head_cell = self.world.get_block(hx, y, hz)
            if (cur != AIR or head_cell != AIR or not SOLID[below] or not SOLID[head_below]
                    or self.player.overlaps(x, y, z) or self.player.overlaps(hx, y, hz)):
                return
            self.edit([(x, y, z, BED), (hx, y, hz, BED_HEAD)])
            if self.gamemode == "survival" and not free:
                self.hotbar_counts[self.sel] = max(0, self.hotbar_counts[self.sel] - 1)
                if self.hotbar_counts[self.sel] == 0:
                    self.hotbar[self.sel] = AIR
            self.sound.event("place", BED)
            return
        if b == TORCH or IS_PLANT[b]:
            if cur != AIR:
                return
            below = self.world.get_block(x, y - 1, z)
            if not SOLID[below] and not (b == REED and below == REED):
                LOG.info("Нужна опора снизу")
                return
        elif b in (WATER, LAVA):
            if cur != AIR:
                return
        else:
            if cur not in (AIR, WATER) or (SOLID[b] and self.player.overlaps(x, y, z)):
                return
        if cur == b:
            return
        self.edit([(x, y, z, b)])
        if self.gamemode == "survival" and not free:
            self.hotbar_counts[self.sel] = max(0, self.hotbar_counts[self.sel] - 1)
            if self.hotbar_counts[self.sel] == 0:
                self.hotbar[self.sel] = AIR
        self.sound.event("place", b)
        LOG.debug("Поставлен %s в %s", NAMES[b], cell)
    def interact(self, button):
        p = self.player
        if button in (mouse.LEFT, mouse.RIGHT):
            self.hand_swing = 1.0
        hit, prev = self.world.raycast(p.eye(), p.forward_vec(), REACH)
        if hit is None:
            return
        hit_block = self.world.get_block(*hit)
        if button == mouse.RIGHT and hit_block in DOOR_BLOCKS:
            x, y, z = hit
            lower_y = y - 1 if hit_block in DOOR_TOP_BLOCKS else y
            bottom_old = self.world.get_block(x, lower_y, z)
            top_old = self.world.get_block(x, lower_y + 1, z)
            self.edit([(x, lower_y, z, DOOR_TOGGLE.get(bottom_old, bottom_old)),
                       (x, lower_y + 1, z, DOOR_TOGGLE.get(top_old, top_old))])
            self.sound.event("place", DOOR)
            return
        if button == mouse.RIGHT and hit_block in (BED, BED_HEAD):
            if self.tod >= 0.55 or self.tod < 0.18:
                self.day += 1
                self.tod = 0.055
                self.update_climate(force=True)
                LOG.info("Вы поспали до рассвета")
            else:
                LOG.info("На кровати можно спать только ночью")
            return
        if button == mouse.RIGHT and prev is not None:
            self.place_block(prev)
        elif button == mouse.MIDDLE:
            b = self.world.get_block(*hit)
            if b in ITEMS:
                self.hotbar[self.sel] = b
                if self.gamemode == "creative":
                    self.hotbar_counts[self.sel] = 64
                self.select(self.sel)
    def change_setting(self, name, d):
        c = self.cfg
        if name == "rd":
            self.rend.rd = max(2, min(14, self.rend.rd + d))
            c["render_distance"] = self.rend.rd
        elif name == "sens":
            c["sensitivity"] = round(max(0.02, min(0.4, c["sensitivity"] + 0.02 * d)), 2)
        elif name == "fov":
            c["fov"] = max(50, min(110, c["fov"] + 5 * d))
        elif name == "volume":
            c["volume"] = max(0., min(1., round(c["volume"] + .1 * d, 4)))
            self.sound.set_volume(c["volume"])
        elif name == "particles":
            c["particles"] = not c["particles"]
        elif name == "bob":
            c["view_bob"] = not c.get("view_bob", True)
        save_settings(c)

    # ------------------------------------------------------------ ввод
    def on_key_release(self, symbol, modifiers):
        if symbol == key.BACKSPACE:
            self._backspace_active = False
        return HANDLED

    def on_mouse_motion(self, x, y, dx, dy):
        if self.state != "play":
            self.mouse = (x, y)
            return
        if self.skip_motion > 0:
            self.skip_motion -= 1
            return
        s = math.radians(self.cfg["sensitivity"])
        p = self.player
        p.yaw += max(-300, min(300, dx)) * s
        p.pitch = max(math.radians(-89), min(math.radians(89), p.pitch + max(-300, min(300, dy)) * s))

    def on_mouse_drag(self, x, y, dx, dy, buttons, modifiers):
        self.on_mouse_motion(x, y, dx, dy)

    def on_mouse_press(self, x, y, button, modifiers):
        self.mouse = (x, y)
        if self.state == "play":
            if self._loading_chunks:
                return HANDLED
            if button == mouse.LEFT:
                self._breaking = True
                self._break_target = None
                self._break_progress = 0.0
                if self.gamemode == "creative":
                    self._creative_break_cd = 0.0
                    self._update_breaking(0.0)
            else:
                self.interact(button)
        elif button == mouse.LEFT:
            self.ui_click(self.ui.hit(x, y))

    def on_mouse_release(self, x, y, button, modifiers):
        if button == mouse.LEFT:
            self._breaking = False
            self._break_target = None
            self._break_progress = 0.0
    def on_mouse_scroll(self, x, y, sx, sy):
        if self.state == "play" and sy:
            self.select(self.sel - int(math.copysign(1, sy)))
        elif self.state == "multi" and sy:
            self.srv_scroll = max(0, self.srv_scroll - int(math.copysign(1, sy)))
        elif self.state == "menu" and self.menu_page == "worlds" and sy:
            vis = getattr(self, "_vis_worlds", 5)
            self.world_scroll = max(0, min(max(0, len(self.world_entries) - vis),
                                           self.world_scroll - int(math.copysign(1, sy))))

    def ui_click(self, ident):
        if ident is None:
            return
        if isinstance(ident, str):
            if ident == "resume":
                self.set_state("play")
            elif ident == "inventory":
                self.set_state("inv")
            elif ident == "settings":
                self.menu_page = "settings"
                self.settings_focus = ""
            elif ident == "back":
                self.menu_page = "main"
                self.settings_focus = ""
            elif ident == "choose_skin":
                self.choose_skin_file()
            elif ident == "console":
                self.open_console()
            elif ident == "quit":
                self.on_close()
            elif ident == "leave":
                self.leave_game()
            elif ident == "singleplayer":
                self.refresh_world_list()
                self.world_error = ""
                self.menu_page = "worlds"
            elif ident == "world_new":
                self.world_form = {"name": "Новый мир", "seed": ""}
                self.world_focus = "name"
                self.world_type = "beautiful"
                self.world_error = ""
                self.menu_page = "create_world"
            elif ident == "world_back":
                self.menu_page = "main"
            elif ident == "world_cancel":
                self.menu_page = "worlds"
            elif ident == "world_create":
                self.create_singleplayer_world()
            elif ident == "multiplayer":
                self.mp_error = ""
                self.set_state("multi")
            elif ident == "mp_back":
                self.show_menu()
            elif ident == "mp_connect":
                self.connect_to()
            elif ident == "mp_refresh":
                self.lan.refresh()
            elif ident == "mp_cancel":
                self.disconnect()
            return
        kind = ident[0]
        if kind == "settings_field":
            self.settings_focus = ident[1]
        elif kind == "world":
            entry = next((item for item in self.world_entries if item["id"] == ident[1]), None)
            if entry is not None:
                self.start_singleplayer(entry)
        elif kind == "world_field":
            self.world_focus = ident[1]
        elif kind == "world_type":
            if ident[1] in ("beautiful", "normal", "flat"):
                self.world_type = ident[1]
        elif kind == "field":
            self.mp_focus = ident[1]
        elif kind == "srv":
            lst = self.lan.list()
            if ident[1] < len(lst):
                srv = lst[ident[1]]
                now = time.time()
                double = self._click[1] == srv["sid"] and now - self._click[0] < 0.45
                self._click = (now, srv["sid"])
                self.mp_sel, self.mp_error = srv["sid"], ""
                self.mp.update(ip=srv["ip"], port=str(srv["port"]))
                if double:
                    self.connect_to()
        elif kind == "set":
            self.change_setting(ident[1], ident[2])
        elif kind == "tab":
            self.inv_tab = ident[1]
        elif kind == "item":
            self.hotbar[self.sel] = ident[1]
            if self.gamemode == "creative":
                self.hotbar_counts[self.sel] = 64
            self.select(self.sel)
        elif kind == "slot":
            self.select(ident[1])
        elif kind == "bag_slot":
            i = int(ident[1])
            if 0 <= i < len(self.main_inventory):
                self.main_inventory[i], self.hotbar[self.sel] = self.hotbar[self.sel], self.main_inventory[i]
                self.main_counts[i], self.hotbar_counts[self.sel] = self.hotbar_counts[self.sel], self.main_counts[i]
        elif kind == "craft":
            self.craft(ident[1])

    def _active_text_value(self):
        if self.state == "chat":
            return self.chat_input
        if self.state == "console":
            return self.console.input
        if self.state == "multi":
            return self.mp.get(self.mp_focus, "")
        if self.menu_page == "settings" and self.settings_focus == "nick":
            return str(self.cfg.get("nick", "Player"))
        if self.state == "menu" and self.menu_page == "create_world":
            return self.world_form.get(self.world_focus, "")
        return ""

    def _set_active_text_value(self, value):
        value = str(value)
        if self.state == "chat":
            self.chat_input = "".join(ch if ch.isprintable() else " " for ch in value)[:200]
        elif self.state == "console":
            self.console.input = "".join(ch if ch.isprintable() else " " for ch in value)[:200]
        elif self.state == "multi":
            limit = FIELD_LIMITS.get(self.mp_focus, 40)
            self.mp[self.mp_focus] = value[:limit]
        elif self.menu_page == "settings" and self.settings_focus == "nick":
            clean = "".join(ch for ch in value if ch.isalnum() or ch == "_")[:16]
            self.cfg["nick"] = clean
            self.mp["nick"] = clean
            save_settings(self.cfg)
        elif self.state == "menu" and self.menu_page == "create_world":
            if self.world_focus == "seed":
                clean = "".join(ch for ch in value if ch.isdigit() or (ch == "-" and not value[:value.index(ch)]))
                self.world_form["seed"] = clean[:12]
            else:
                clean = "".join(ch for ch in value if ch.isprintable() and ch not in "\\/:*?\"<>|")
                self.world_form["name"] = clean[:32]

    def _delete_input_char(self):
        value = self._active_text_value()
        if value:
            self._set_active_text_value(value[:-1])

    def _clipboard_text(self):
        try:
            import tkinter as tk
            root = tk.Tk()
            root.withdraw()
            try:
                return root.clipboard_get()
            finally:
                root.destroy()
        except Exception:
            return ""

    def _paste_into_input(self):
        value = self._active_text_value()
        pasted = self._clipboard_text()
        if not pasted:
            return
        if self.state == "multi":
            self.mp_type(pasted)
        elif self.menu_page == "settings" and self.settings_focus == "nick":
            self._set_active_text_value(value + pasted)
        elif self.state == "menu" and self.menu_page == "create_world":
            self._set_active_text_value(value + pasted)
        else:
            self._set_active_text_value(value + pasted.replace("\r", " ").replace("\n", " "))

    def choose_skin_file(self):
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            path = filedialog.askopenfilename(
                title="Выбрать Minecraft-скин",
                filetypes=(("PNG skin", "*.png"), ("Все файлы", "*.*")))
            root.destroy()
            if not path:
                return
            used = self.viewmodel.reload_skin(path, strict=True)
            self.cfg["skin_path"] = used
            save_settings(self.cfg)
            if self.net is not None and self.net_ready:
                self.net.send({"t": "skin", "skin": self.viewmodel.skin_png_b64,
                               "skin_legacy": bool(self.viewmodel.skin_legacy)})
            LOG.info("Скин выбран: %s", os.path.basename(used))
        except Exception as exc:
            LOG.error("Не удалось загрузить скин: %s", exc)

    def on_key_press(self, symbol, modifiers):
        st = self.state
        if modifiers & key.MOD_CTRL and symbol == key.A:
            self._set_active_text_value("")
            return HANDLED
        if modifiers & key.MOD_CTRL and symbol == key.V:
            self._paste_into_input()
            return HANDLED
        if symbol == key.BACKSPACE and st in ("chat", "console", "multi", "menu"):
            self._delete_input_char()
            self._backspace_active = True
            self._backspace_delay = 0.34
            return HANDLED
        if symbol == key.F11:
            self.set_fullscreen(not self.fullscreen)
            return HANDLED
        if symbol == key.F8 and self.editorlink:
            self.editorlink.toggle_mouse()
            return HANDLED
        if symbol == key.F3:
            self.show_hud = not self.show_hud
            return HANDLED
        if st == "play" and symbol == key.F5:
            self.camera_mode = (self.camera_mode + 1) % 3
            self._breaking = False
            LOG.info("Камера: %s", ("от первого лица", "третье лицо сзади", "третье лицо спереди")[self.camera_mode])
            return HANDLED
        if st in MENU_STATES:
            self.menu_key(symbol, modifiers)
            return HANDLED
        if st == "chat":
            if symbol == key.ESCAPE:
                self.set_state("play")
            elif symbol in (key.RETURN, key.ENTER):
                text, self.chat_input = self.chat_input, ""
                self.set_state("play")
                self.send_chat(text)
            elif symbol == key.UP and self.chat_history:
                self.chat_history_index = max(0, self.chat_history_index - 1)
                self.chat_input = self.chat_history[self.chat_history_index]
            elif symbol == key.DOWN and self.chat_history:
                self.chat_history_index = min(len(self.chat_history), self.chat_history_index + 1)
                self.chat_input = (self.chat_history[self.chat_history_index]
                                   if self.chat_history_index < len(self.chat_history) else "")
            elif symbol == key.PAGEUP:
                self.chat_scroll = min(60, getattr(self, "chat_scroll", 0) + 5)
            elif symbol == key.PAGEDOWN:
                self.chat_scroll = max(0, getattr(self, "chat_scroll", 0) - 5)
            return HANDLED
        c = self.console
        if st == "console":
            if symbol in (key.ESCAPE, key.QUOTELEFT, key.F2):
                self.set_state("play")
            elif symbol in (key.RETURN, key.ENTER):
                line, c.input = c.input, ""
                c.execute(line)
            elif symbol == key.UP:
                c.history_move(-1)
            elif symbol == key.DOWN:
                c.history_move(1)
            elif symbol == key.PAGEUP:
                c.scroll += 5
            elif symbol == key.PAGEDOWN:
                c.scroll = max(0, c.scroll - 5)
            return HANDLED
        if symbol == key.ESCAPE:
            if st == "play":
                self.set_state("pause")
            elif st == "pause" and self.menu_page != "main":
                self.menu_page = "main"
            else:
                self.set_state("play")
        elif symbol in (key.QUOTELEFT, key.F2):
            self.open_console(swallow="`~ёЁ" if symbol == key.QUOTELEFT else None)
        elif st == "inv":
            if symbol == key.E:
                self.set_state("play")
            elif key._1 <= symbol <= key._9 and self.hover_item is not None:
                self.hotbar[symbol - key._1] = self.hover_item
                self.select(symbol - key._1)
        elif st == "play":
            p = self.player
            if symbol == key.E:
                self.set_state("inv")
            elif key._1 <= symbol <= key._9:
                self.select(symbol - key._1)
            elif symbol == key.F:
                if self.gamemode == "creative":
                    p.fly = not p.fly
                    p.vel[1] = 0.0
                else:
                    LOG.info("Полёт доступен только в творческом режиме")
            elif symbol == key.Q:
                self.drop_selected()
            elif symbol in (key.RETURN, key.ENTER):
                self.open_chat()
            elif symbol == key.SLASH:
                self.open_chat("/", swallow="/")
            elif symbol == key.T and self.net is not None:
                self.open_chat(swallow="tTеЕ")                    # в сети T — чат, как в Minecraft
            elif symbol == key.T:
                self.tod_run = not self.tod_run
            elif symbol == key.G and self.net is None:
                self.tod = 0.75 if self.daylight > 0.5 else 0.25
            elif symbol == key.BRACKETRIGHT:
                self.change_setting("rd", 1)
            elif symbol == key.BRACKETLEFT:
                self.change_setting("rd", -1)
        return HANDLED                                   # не даём pyglet закрыть окно по Esc

    def menu_key(self, symbol, modifiers):
        st = self.state
        if st == "connecting":
            if symbol == key.ESCAPE:
                self.disconnect()
        elif st == "menu":
            if symbol == key.ESCAPE and self.menu_page != "main":
                self.menu_page = "worlds" if self.menu_page == "create_world" else "main"
            elif self.menu_page == "create_world":
                if symbol in (key.RETURN, key.ENTER):
                    self.create_singleplayer_world()
                elif symbol == key.TAB:
                    self.world_focus = "seed" if self.world_focus == "name" else "name"
        elif st == "multi":
            f = self.mp_focus
            if symbol == key.ESCAPE:
                self.show_menu()
            elif symbol in (key.RETURN, key.ENTER):
                self.connect_to()
            elif symbol == key.TAB:
                order = ("nick", "ip", "port")
                step = -1 if modifiers & key.MOD_SHIFT else 1
                self.mp_focus = order[(order.index(f) + step) % 3]
            elif symbol == key.V and modifiers & key.MOD_CTRL:
                try:
                    self.mp_type(self.get_clipboard_text())       # есть в pyglet >= 2.1
                except Exception:
                    pass

    def mp_type(self, text):
        f = self.mp_focus
        for ch in text.strip():
            if len(self.mp[f]) >= FIELD_LIMITS[f]:
                break
            if (f == "nick" and (ch.isalnum() or ch == "_")) or (f == "port" and ch.isdigit()) or \
                    (f == "ip" and (ch.isalnum() or ch in ".:-")):
                self.mp[f] += ch
        self.mp_error = ""
        if f != "nick":
            self.mp_sel = None

    def on_text(self, text):
        st = self.state
        if self.menu_page == "settings" and self.settings_focus == "nick":
            current = str(self.cfg.get("nick", ""))
            for ch in text:
                if ch.isalnum() or ch == "_":
                    current += ch
            current = current[:16]
            self.cfg["nick"] = current
            self.mp["nick"] = current
            save_settings(self.cfg)
            return
        if st == "menu" and self.menu_page == "create_world":
            key_name = self.world_focus
            if key_name not in self.world_form:
                return
            current = self.world_form[key_name]
            for ch in text:
                if not ch.isprintable() or len(current) >= (32 if key_name == "name" else 12):
                    continue
                if key_name == "seed" and not (ch.isdigit() or (ch == "-" and not current)):
                    continue
                if key_name == "name" and ch in "\\/:*?\"<>|":
                    continue
                current += ch
            self.world_form[key_name] = current
            self.world_error = ""
            return
        if st == "multi":
            if text.isprintable():
                self.mp_type(text)
            return
        if st not in ("console", "chat"):
            return
        if self._swallow and text in self._swallow:         # символ клавиши, которой открыли окно
            self._swallow = None
            return
        self._swallow = None
        if not text.isprintable():
            return
        if st == "console" and len(self.console.input) < 200:
            self.console.input += text
        elif st == "chat" and len(self.chat_input) < 200:
            self.chat_input += text

    def on_deactivate(self):
        if self.state == "play":
            self.set_state("pause", center=False)        # свернули окно — автопауза

    def on_close(self):
        if self.net is None:
            self.save_active_world()
        pyglet.clock.unschedule(self.update)
        self.sound.close()
        save_settings(self.cfg)
        if self.net is not None:
            self.net.close()
        self.lan.stop()
        self.sky.release()
        self.viewmodel.release()
        self.item_drops.release()
        self.remote.release()
        self.rend.shutdown()
        super().on_close()

    # ------------------------------------------------------------ отрисовка
    def _effective_fov(self, player=None):
        player = player or self.cam_player()
        sprint = max(0.0, min(1.0, float(getattr(player, "sprint_blend", 0.0))))
        return min(120.0, float(self.cfg["fov"]) + 8.0 * sprint)

    def _camera_transform(self, player, aspect):
        mode = self.camera_mode if self.state not in MENU_STATES else 0
        if mode == 0:
            cam = player.eye()
            forward = player.forward_vec()
            right, up = player.right_up()
        else:
            player_forward = player.forward_vec()
            target = player.pos + np.array([0.0, 1.05, 0.0])
            if mode == 1:
                cam = player.pos - player_forward * 4.6 + np.array([0.0, 1.65, 0.0])
            else:
                cam = player.pos + player_forward * 4.6 + np.array([0.0, 1.65, 0.0])
            forward = target - cam
            forward = forward / max(1e-8, float(np.linalg.norm(forward)))
            world_up = np.array([0.0, 1.0, 0.0])
            right = np.cross(forward, world_up)
            right = right / max(1e-8, float(np.linalg.norm(right)))
            up = np.cross(right, forward)
        view = np.eye(4)
        view[0, :3], view[1, :3], view[2, :3] = right, up, -forward
        near, far = 0.08, 600.0
        t = 1.0 / math.tan(math.radians(self._effective_fov(player)) / 2.0)
        projection = np.zeros((4, 4))
        projection[0, 0], projection[1, 1] = t / max(0.1, aspect), t
        projection[2, 2], projection[2, 3] = (far + near) / (near - far), 2 * far * near / (near - far)
        projection[3, 2] = -1.0
        return cam, projection @ view, CameraBasis(forward, right, up), mode


    def apply_display_settings(self, width=None, height=None, fullscreen=None):
        """Apply window resolution/fullscreen and persist it in settings.json."""
        if width is not None and height is not None:
            width, height = int(width), int(height)
            if not (800 <= width <= 3840 and 600 <= height <= 2160):
                raise ValueError("Разрешение должно быть от 800x600 до 3840x2160")
            self.cfg["window_width"], self.cfg["window_height"] = width, height
            if not self.fullscreen:
                self.set_size(width, height)
        if fullscreen is not None:
            self.set_fullscreen(bool(fullscreen))
            self.cfg["fullscreen"] = bool(fullscreen)
        save_settings(self.cfg)

    def _reset_screen_fbo(self, fbw, fbh):
        """Сбрасывает viewport И scissor экранного FBO (moderngl помнит размер на момент создания)."""
        fbw, fbh = max(1, fbw), max(1, fbh)
        screen = self.ctx.screen
        screen.use()
        screen.viewport = (0, 0, fbw, fbh)
        screen.scissor = None
        self.ctx.viewport = (0, 0, fbw, fbh)

    def on_resize(self, width, height):
        result = super().on_resize(width, height)
        if hasattr(self, "ctx") and self.ctx is not None:
            try:
                fbw, fbh = self.get_framebuffer_size()
                self._reset_screen_fbo(fbw, fbh)
            except Exception:
                pass
        return result

    def on_draw(self):
        now = time.perf_counter()
        dt, self._frame_t = now - self._frame_t, now
        if dt > 0:
            self.fps += (1.0 / dt - self.fps) * 0.08
        fbw, fbh = self.get_framebuffer_size()
        ctx = self.ctx
        self.layouts.update()
        if self.editorlink:
            self.editorlink.poll()
        self._reset_screen_fbo(fbw, fbh)
        p = self.cam_player()
        cam, mvp, view, camera_mode = self._camera_transform(p, fbw / max(1, fbh))
        in_water = self.world.get_block(math.floor(cam[0]), math.floor(cam[1]), math.floor(cam[2])) == WATER
        if in_water:
            fog = np.array([0.08, 0.22, 0.45]) * (0.25 + 0.75 * self.daylight)
            fog_start, fog_end = 0.0, 22.0
        else:
            fog = self.sky_color
            fog_end = max(12.0, (self.rend.rd * CS - 2.0) *
                          (1 - .38 * max(self.climate.rain, self.climate.snow, self.climate.haze)))
            fog_start = fog_end * 0.45
        ctx.clear(float(fog[0]), float(fog[1]), float(fog[2]), 1.0)
        frame_fov = self._effective_fov(p)
        if not in_water:
            self.sky.draw(view, fbw / max(1, fbh), frame_fov, cam, self.climate)
        self.target = None
        if self.state == "play":
            self.target, _ = self.world.raycast(p.eye(), p.forward_vec(), REACH)
        self._cam, self._mvp = cam, mvp
        mvp_bytes = self.rend.draw(mvp, cam, self.daylight, fog, fog_start, fog_end, self.target,
                                   foliage=self.foliage.foliage_color, winter=self.foliage.winter_cover)
        if self.net_ready and self.state not in MENU_STATES:
            self.remote.draw(mvp_bytes, cam, self.daylight, fog, fog_start, fog_end,
                             forward=view.forward_vec(), fov=frame_fov,
                             aspect=fbw / max(1, fbh))
        # Dropped blocks use the same frustum test as remote avatars, not merely a
        # front/back test; off-screen entities skip vertex building and draw calls.
        self.item_drops.draw(mvp_bytes, cam, fog, fog_start, fog_end,
                             forward=view.forward_vec(), fov=frame_fov,
                             aspect=fbw / max(1, fbh))
        if self.state == "play" and camera_mode != 0:
            anim = getattr(self.viewmodel, "_anim", None) or {}
            vel = self.player.vel
            walk_amp = min(1.0, math.hypot(float(vel[0]), float(vel[2])) / 4.0) if self.player.on_ground else 0.0
            now_t = time.perf_counter()
            body_dt = min(0.1, now_t - getattr(self, "_body_yaw_t", now_t))
            self._body_yaw_t = now_t
            if getattr(self, "_body_yaw", None) is None:
                self._body_yaw = float(self.player.yaw)
            self._body_yaw = update_body_yaw(self._body_yaw, float(self.player.yaw), walk_amp > 0.05, body_dt)
            self.remote.draw_entity(mvp_bytes, cam, self.player.pos, self._body_yaw, self.player.pitch,
                                    math.sin(self.player.walk_phase) * 1.15 * walk_amp, self.player.sneak_blend,
                                    head_yaw=self.player.yaw,
                                    run=float(self.player.sprint_blend) if self.player.on_ground else 0.0,
                                    skin_texture=self.viewmodel.skin_texture,
                                    legacy_skin=self.viewmodel.skin_legacy,
                                    attack=anim.get("sw") or 0.0, idle=time.perf_counter(),
                                    held_block=self.hotbar[self.sel] if self.hotbar[self.sel] > 0 else 0)
        right, up = view.right_up()
        self.particles.draw(mvp_bytes, cam, right, up)
        if self._weather_visible and not in_water and self.climate.rain + self.climate.snow > 0:
            # Sky depth testing hides drops behind foliage/roofs. Weather remains visible
            # beneath trees, but is disabled in deep underground spaces.
            self.sky.precip(mvp_bytes, cam, self.climate, False, weather_time=time.perf_counter())
        # Draw the first-person arm last in the transparent pass. Depth testing stays
        # enabled against the opaque world buffer, so nearby blocks still occlude it.
        if self.state == "play" and camera_mode == 0:
            self.viewmodel.draw(self.player, fbw, fbh, self.hotbar[self.sel], self.hand_swing, frame_fov, self.daylight)
        if self.editorlink:
            self.editorlink.capture_if_requested(fbw, fbh)
        self.draw_ui(fbw, fbh, in_water)

    def ui_scene(self):
        """Имя сцены раскладки для текущего состояния (ключи layouts/ui.json)."""
        st = self.state
        if st == "menu":
            return {"settings": "settings", "worlds": "worlds", "create_world": "create_world"}.get(self.menu_page, "menu")
        if st == "pause":
            return "settings" if self.menu_page == "settings" else "pause"
        if st in ("multi", "connecting", "inv", "chat", "console"):
            return st
        return "play"

    def _layer(self, ui, scene, builtin=None):
        """Встроенный экран рисуется только если сцена не заменена раскладкой; виджеты раскладки — поверх."""
        if builtin is not None and not self.layouts.replaces(scene):
            builtin()
        self.layouts.draw(self, ui, scene)

    def draw_ui(self, fbw, fbh, in_water):
        ui = self.ui
        ui.begin(fbw, fbh, fbw / max(1, self.width))
        ui.mouse = self.mouse
        st = self.state
        if st in MENU_STATES:
            self._layer(ui, self.ui_scene(), lambda: menu.draw(self, ui))
            ui.flush()
            return
        if in_water:
            ui.rect(0, 0, self.width, self.height, (26, 64, 180, 90))
        if self.net_ready:
            self.draw_nametags(ui)
        if st in ("play", "console", "chat"):
            self._layer(ui, "play", lambda: hud.draw_hud(self, ui, True, with_chat=False))
        if st == "chat":
            self._layer(ui, "chat", lambda: hud.draw_chat(self, ui, hud.scale(self)))
        elif st == "console":
            self._layer(ui, "console", lambda: hud.draw_console(self, ui))
        elif st == "pause":
            self._layer(ui, self.ui_scene(), lambda: hud.draw_pause(self, ui))
        elif st == "inv":
            self._layer(ui, "inv", lambda: hud.draw_inventory(self, ui))
        if self._loading_chunks and self.state not in MENU_STATES:
            u = max(0.65, min(1.25, self.width / 1280.0))
            panel_w, panel_h = 360*u, 112*u
            px, py = (self.width-panel_w)/2, (self.height-panel_h)/2
            ui.rect(0, 0, self.width, self.height, (8, 10, 16, 145))
            ui.rect(px, py, panel_w, panel_h, (27, 28, 35, 245))
            ui.border(px, py, panel_w, panel_h, 2*u, (130, 103, 78, 255))
            ui.text("ЗАГРУЗКА МИРА", self.width/2, py+78*u, 15*u,
                    (248, 235, 214, 255), "center", "center", bold=True)
            percent = int(max(0.0, min(1.0, self._loading_progress))*100)
            ui.text(f"Подготовка чанков · {percent}%", self.width/2, py+53*u, 9*u,
                    (208, 194, 174, 255), "center", "center")
            bar_x, bar_y, bar_w, bar_h = px+28*u, py+24*u, panel_w-56*u, 9*u
            ui.rect(bar_x, bar_y, bar_w, bar_h, (12, 13, 18, 255))
            ui.rect(bar_x+2*u, bar_y+2*u, max(0.0, (bar_w-4*u)*self._loading_progress), bar_h-4*u,
                    (199, 135, 78, 255))
        ui.flush()

    def draw_nametags(self, ui):
        for nick, x, y, _ in self.remote.tags(self._cam, self._mvp, self.width, self.height):
            w = len(nick) * 7 + 16
            ui.rect(x - w / 2, y - 9, w, 18, (0, 0, 0, 120))
            ui.text(nick, x, y, 10, (255, 255, 255, 240), "center", "center", shadow=True)

    # ------------------------------------------------------------ команды консоли
    def register_commands(self):
        r = self.console.register
        r("help", self.cmd_help, "help — список команд")
        r("clear", lambda a: self.console.lines.clear(), "clear — очистить консоль")
        r("pos", lambda a: LOG.info("XYZ %.2f %.2f %.2f, yaw %.0f°, pitch %.0f°", *self.player.pos,
                                    math.degrees(self.player.yaw) % 360, math.degrees(self.player.pitch)),
          "pos — где я")
        r("tp", self.cmd_tp, "tp x y z — телепорт")
        r("spawn", lambda a: (self.player.respawn(), LOG.info("Вы на точке спавна")), "spawn — на спавн")
        r("fly", self.cmd_fly, "fly [on|off] — полёт")
        r("time", self.cmd_time, "time day|night|sunset|sunrise|stop|run|<час 0-24>")
        r("season", self.cmd_season, "season/сезон spring|summer|autumn|winter/весна|лето|осень|зима")
        r("сезон", self.cmd_season, "сезон весна|лето|осень|зима — сменить сезон")
        r("skin", self.cmd_skin, "skin [путь к PNG|default] — скин руки от текстуры персонажа")
        r("give", self.cmd_give, "give <блок> [слот 1-9] — положить блок в слот")
        r("speed", self.cmd_speed, "speed <множитель 0.2-5>")
        r("rd", lambda a: self.cmd_setting("rd", a), "rd <2-14> — дальность прорисовки")
        r("fov", lambda a: self.cmd_setting("fov", a), "fov <50-110>")
        r("particles", self.cmd_particles, "particles on|off")
        r("boom", self.cmd_boom, "boom [радиус 1-6] — взрыв там, куда смотрите")
        r("stats", self.cmd_stats, "stats — чанки, меши, частицы, FPS")
        r("loglevel", self.cmd_loglevel, "loglevel debug|info — подробность лога")
        r("say", self.cmd_say, "say <текст> — сообщение в чат")
        r("players", self.cmd_players, "players — игроки на сервере")
        r("disconnect", lambda a: self.leave_game() if self.net else LOG.info("Вы не подключены к серверу"),
          "disconnect — выйти с сервера")
        r("seed", lambda a: LOG.info("Seed: %s", self.world.seed), "seed — показать seed мира")
        r("biome", lambda a: LOG.info("Биом: %s", ("луг", "зима", "болото", "пустыня")[self.world.biome(math.floor(self.player.pos[0]), math.floor(self.player.pos[2]))]), "biome — текущий биом")
        r("weather", self.cmd_weather, "weather clear|rain|snow — погода (локальный эффект)")
        r("setblock", self.cmd_setblock, "setblock <блок> — поставить блок перед собой")
        r("gamemode", self.cmd_gamemode, "gamemode survival|creative — переключить полёт")
        r("where", lambda a: LOG.info("Чанк %d %d · биом %d", math.floor(self.player.pos[0]) >> 4, math.floor(self.player.pos[2]) >> 4, self.world.biome(math.floor(self.player.pos[0]), math.floor(self.player.pos[2]))), "where — координаты чанка и биом")

    def cmd_help(self, a):
        for name, (_, h) in sorted(self.console.commands.items()):
            LOG.info(h or name)

    def cmd_tp(self, a):
        x, y, z = (float(v) for v in a[:3])
        self.player.pos[:] = (x, y, z)
        self.player.vel[:] = 0
        LOG.info("Телепорт: %.1f %.1f %.1f", x, y, z)

    def cmd_fly(self, a):
        p = self.player
        if not a:
            requested = not p.fly
        else:
            token = a[0].lower()
            if token in ("on", "1", "вкл", "true"):
                requested = True
            elif token in ("off", "0", "выкл", "false"):
                requested = False
            else:
                LOG.info("Использование: fly [on|off]")
                return
        if requested and self.gamemode != "creative":
            p.fly = False
            LOG.info("Полёт доступен только в творческом режиме")
            return
        p.fly = requested
        p.vel[1] = 0.0
        LOG.info("Полёт: %s", "вкл" if p.fly else "выкл")

    def cmd_say(self, a):
        self.send_chat(" ".join(a))

    def cmd_players(self, a):
        if not self.net_ready:
            LOG.info("Вы не подключены к серверу")
            return
        names = [self.mp["nick"]] + [p.nick for p in self.remote.players.values()]
        LOG.info("Игроков онлайн: %d — %s", len(names), ", ".join(names))

    def cmd_time(self, a):
        if self.net is not None:
            LOG.warning("В сетевой игре время задаёт сервер (команда time на консоли сервера)")
            return
        if not a:
            LOG.info("tod = %.3f (%s)", self.tod, "идёт" if self.tod_run else "стоп")
            return
        w = a[0].lower()
        presets = {"day": 0.25, "noon": 0.25, "night": 0.75, "midnight": 0.75, "sunset": 0.5, "sunrise": 0.0}
        if w in presets:
            self.tod = presets[w]
        elif w == "stop":
            self.tod_run = False
        elif w == "run":
            self.tod_run = True
        else:
            self.tod = ((float(w) - 6) % 24) / 24
        LOG.info("Время обновлено")

    def cmd_season(self, a):
        if self.net is not None:
            LOG.info("Календарь задаёт сервер")
            return
        aliases = {"spring": 0, "весна": 0, "summer": 1, "лето": 1,
                   "autumn": 2, "осень": 2, "fall": 2, "winter": 3, "зима": 3}
        if not a or a[0].lower() not in aliases:
            LOG.info("Сезон: %s · используйте /сезон весна|лето|осень|зима", self.climate.season_name)
            return
        season_index = aliases[a[0].lower()]
        self.day = (self.day // 8) * 8 + 2 * season_index
        # Не строим чанки и не трогаем OpenGL из команды. Климат обновится на следующем тике.
        self._climate_cache_key = None
        LOG.info("Сезон установлен: %s", ("Весна", "Лето", "Осень", "Зима")[season_index])

    def cmd_skin(self, a):
        if not a:
            LOG.info('Текущий скин: %s · замените skin.png в папке игры или выполните /skin "путь"', self.viewmodel.skin_path)
            return
        path = " ".join(a)
        if path.lower() in ("default", "reset", "стандарт"):
            path = os.path.join(RES, "resources", "default_skin.png")
        try:
            used = self.viewmodel.reload_skin(path, strict=True)
            self.cfg["skin_path"] = used
            save_settings(self.cfg)
            if self.net is not None and self.net_ready:
                self.net.send({"t": "skin", "skin": self.viewmodel.skin_png_b64,
                               "skin_legacy": self.viewmodel.skin_legacy})
            LOG.info("Скин персонажа загружен: %s", used)
        except Exception as exc:
            LOG.error("Не удалось загрузить скин: %s", exc)

    def cmd_give(self, a):
        if not a:
            LOG.warning("give <блок> [слот]; блоки: %s", ", ".join(NAMES[b].lower() for b in ITEMS))
            return
        slot = self.sel
        if len(a) > 1 and a[-1].isdigit() and 1 <= int(a[-1]) <= 9:
            slot, a = int(a[-1]) - 1, a[:-1]
        b = block_by_name(" ".join(a))
        if b is None:
            LOG.warning("Нет такого блока")
            return
        self.hotbar[slot] = b
        self.hotbar_counts[slot] = 64
        self.select(slot)
        LOG.info("Слот %d: %s x64", slot + 1, NAMES[b])

    def cmd_speed(self, a):
        self.player.speed_mul = max(0.2, min(5.0, float(a[0])))
        LOG.info("Скорость x%.1f", self.player.speed_mul)

    def cmd_setting(self, name, a):
        if not a:
            LOG.info("%s = %s", name, self.rend.rd if name == "rd" else self.cfg[name])
            return
        v = int(a[0])
        if name == "rd":
            self.rend.rd = max(2, min(14, v))
            self.cfg["render_distance"] = self.rend.rd
        else:
            self.cfg[name] = max(50, min(110, v))
        save_settings(self.cfg)
        LOG.info("%s = %s", name, self.rend.rd if name == "rd" else self.cfg[name])

    def cmd_particles(self, a):
        self.cfg["particles"] = (a[0].lower() in ("on", "1", "вкл")) if a else not self.cfg["particles"]
        save_settings(self.cfg)
        LOG.info("Частицы: %s", "вкл" if self.cfg["particles"] else "выкл")

    def cmd_boom(self, a):
        if self.net is not None:
            LOG.warning("boom отключён в сетевой игре")
            return
        r = max(1.0, min(6.0, float(a[0]) if a else 3.0))
        p = self.player
        hit, _ = self.world.raycast(p.eye(), p.forward_vec(), 60.0)
        if hit is None:
            LOG.warning("Некуда бабахнуть: цель дальше 60 блоков")
            return
        ri = int(r)
        cells = [(hit[0] + dx, hit[1] + dy, hit[2] + dz) for dx in range(-ri, ri + 1)
                 for dy in range(-ri, ri + 1) for dz in range(-ri, ri + 1) if dx * dx + dy * dy + dz * dz <= r * r]
        t0 = time.perf_counter()
        n = self.break_cells(cells, per=2)
        LOG.info("Взрыв: %d блоков за %.0f мс", n, (time.perf_counter() - t0) * 1000)

    def cmd_weather(self, a):
        if not a:
            LOG.info("Погода сейчас: %s", self.climate.weather_name)
            return
        mode = a[0].lower()
        if mode not in ("clear", "rain", "snow", "auto"):
            LOG.info("weather clear|rain|snow|auto")
            return
        self.weather_override = None if mode == "auto" else mode
        self.update_climate()
        LOG.info("Погода: %s", "автоматически" if mode == "auto" else {"clear":"ясно","rain":"дождь","snow":"снег"}[mode])

    def cmd_setblock(self, a):
        if not a:
            LOG.warning("Использование: setblock <блок>")
            return
        b = block_by_name(" ".join(a))
        if b is None:
            LOG.warning("Неизвестный блок")
            return
        hit, prev = self.world.raycast(self.player.eye(), self.player.forward_vec(), REACH)
        if hit is None:
            LOG.warning("Нет блока перед прицелом")
            return
        previous = self.hotbar[self.sel]
        self.hotbar[self.sel] = b
        self.place_block(prev if prev is not None else hit, free=True)
        self.hotbar[self.sel] = previous

    def cmd_gamemode(self, a):
        if not a or a[0].lower() not in ("survival", "creative"):
            LOG.info("gamemode survival|creative")
            return
        self.gamemode = a[0].lower()
        if self.gamemode == "survival":
            self.player.fly = False
            self.hotbar = [AIR] * 9
            self.hotbar_counts = [0] * 9
            self.main_inventory = [AIR] * 27
            self.main_counts = [0] * 27
            LOG.info("Инвентарь выживания очищен")
        else:
            self.player.fly = True
        self._breaking = False
        self.save_active_world()
        LOG.info("Режим: %s", self.gamemode)
    def cmd_stats(self, a):
        LOG.info("FPS %.0f · чанков %d · мешей %d · в очереди %d · частиц %d", self.fps, len(self.world.chunks),
                 len(self.rend.meshes), len(self.rend.remesh) + len(self.rend.pending), self.particles.n)

    def cmd_loglevel(self, a):
        lvl = logging.DEBUG if a and a[0].lower() == "debug" else logging.INFO
        LOG.console_handler.setLevel(lvl)
        LOG.info("Уровень лога в консоли: %s", logging.getLevelName(lvl))


def run():
    Game()
    # Pyglet defaults to a 60 Hz redraw interval when interval is omitted.
    # interval=0 keeps vsync disabled and lets the GPU/CPU determine render FPS;
    # simulation remains bounded by the fixed-step accumulators in Game.update.
    pyglet.app.run(0)
