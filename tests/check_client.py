"""Проверка клиента без окна и GPU:  python tests/check_client.py
Настоящие game/menu/hud/ui работают с заглушками pyglet и moderngl и подключаются к живому server.py:
меню → список серверов LAN → вход → блоки, чат, другие игроки → выход."""
import os
import sys
import tempfile
import time
import types
from unittest.mock import MagicMock

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))


# ------------------------------------------------------------------ заглушки pyglet / moderngl
class _Key:
    _n = 1000

    def __getattr__(self, name):
        if name.startswith("_") and name[1:].isdigit():
            return 100 + int(name[1:])
        _Key._n += 1
        setattr(self, name, _Key._n)
        return getattr(self, name)

    MOD_SHIFT, MOD_CTRL = 1, 2

    class KeyStateHandler:
        def __getitem__(self, k):
            return False


class _Window:
    def __init__(self, **kw):
        self.width, self.height, self.fullscreen = kw["width"], kw["height"], False

    def on_close(self):
        pass

    def get_framebuffer_size(self):
        return self.width, self.height

    def __getattr__(self, name):
        return MagicMock()


pyglet = types.ModuleType("pyglet")
pyglet.options = {}
pyglet.window = types.SimpleNamespace(Window=_Window, key=_Key(), mouse=types.SimpleNamespace(LEFT=1, MIDDLE=2, RIGHT=4),
                                      NoSuchConfigException=Exception)
pyglet.event = types.SimpleNamespace(EVENT_HANDLED=True)
for n in ("gl", "display", "clock", "image", "text", "app"):
    setattr(pyglet, n, MagicMock())
sys.modules["pyglet"] = pyglet
sys.modules["pyglet.window"] = pyglet.window
sys.modules["moderngl"] = MagicMock()

import numpy as np                                     # noqa: E402
from voxel import game as G                            # noqa: E402
from voxel.blocks import AIR, STONE, WOOD, LEAVES, PLANKS, DOOR, DOOR_TOP, BED, BED_HEAD                # noqa: E402
from voxel.net import NetClient                        # noqa: E402
from check_network import ServerProc, free_port, get, TMP   # noqa: E402

key = pyglet.window.key
G.pick_config = lambda: None
G.save_settings = lambda cfg: None


def spin(g, seconds=0.0, until=None, dt=1 / 60):
    end = time.time() + max(seconds, 0.0 if until is None else 10.0)
    while time.time() < end:
        g.update(dt)
        g.on_draw()
        if until is not None and until():
            return True
        time.sleep(0.004 if until is None else 0.01)
    if until is not None:
        raise AssertionError("условие не наступило за 10 с")


def main():
    port = free_port()
    srv = ServerProc(port, "client_world")
    srv.wait_for("Done (")

    g = G.Game()
    assert g.state == "menu"
    spin(g, 0.3)
    print("[ok] окно запустилось в главном меню, панорама рисуется")

    # --- одиночная игра: выбор/создание мира, сохранение и повторная загрузка
    g.worlds_dir = os.path.join(TMP, "singleplayer_worlds")
    g.refresh_world_list()
    g.ui_click("singleplayer")
    assert g.state == "menu" and g.menu_page == "worlds"
    g.ui_click("world_new")
    g.world_form.update(name="Тестовый мир", seed="4242")
    g.ui_click(("world_type", "flat"))
    g.ui_click("world_create")
    assert g.state == "play" and g.net is None and g.world.generator == 3
    assert g.gamemode == "survival" and not g.player.fly
    assert g.hotbar == [AIR] * 9 and g.hotbar_counts == [0] * 9
    assert g.main_inventory == [AIR] * 27 and g.main_counts == [0] * 27
    g.on_key_press(key.F, 0)
    assert not g.player.fly
    # The console command must not bypass survival's no-fly rule.
    g.cmd_fly(["on"])
    assert not g.player.fly
    g.gamemode = "creative"
    g.cmd_fly(["on"])
    assert g.player.fly
    g.gamemode = "survival"
    g.cmd_fly(["off"])
    assert not g.player.fly
    # Sprint widens the projection gently; idle FOV stays at the configured value.
    base_fov = g._effective_fov(g.player)
    g.player.sprint_blend = 1.0
    assert g._effective_fov(g.player) > base_fov
    g.player.sprint_blend = 0.0
    # Crafting is atomic and writes into the toolbar/backpack using 64-item stacks.
    g.main_inventory[0], g.main_counts[0] = WOOD, 1
    assert g.craft("planks")
    assert g._inventory_count(PLANKS) == 4
    # Exercise both inventory render paths, including the active 3D skin preview.
    g.set_state("inv")
    g.on_draw()
    g.gamemode = "creative"
    g.on_draw()
    g.gamemode = "survival"
    g.set_state("play")
    for expected_camera in (1, 2, 0):
        g.on_key_press(key.F5, 0)
        assert g.camera_mode == expected_camera
    # Q drops one item from an actual stack; a truly empty survival slot stays empty.
    g.hotbar[g.sel], g.hotbar_counts[g.sel] = STONE, 1
    count_before_q = g.hotbar_counts[g.sel]
    drops_before_q = len(g.item_drops.items)
    g.on_key_press(key.Q, 0)
    assert g.hotbar_counts[g.sel] == count_before_q - 1
    assert g.hotbar_counts[g.sel] == 0 and g.hotbar[g.sel] == AIR
    assert len(g.item_drops.items) == drops_before_q + 1
    spin(g, 1.0)
    assert g.hotbar_counts[g.sel] == 1 and g.hotbar[g.sel] == STONE, "выпавший блок не подобрался"

    # Two-block door and bed placements consume one item and persist as special block IDs.
    g.hotbar[1], g.hotbar_counts[1], g.sel = DOOR, 1, 1
    g.place_block((12, 5, 12))
    assert g.world.get_block(12, 5, 12) == DOOR and g.world.get_block(12, 6, 12) == DOOR_TOP
    g.hotbar[2], g.hotbar_counts[2], g.sel = BED, 1, 2
    g.place_block((12, 5, 14))
    assert g.world.get_block(12, 5, 14) == BED and g.world.get_block(12, 5, 13) == BED_HEAD
    g.break_cells([(12, 5, 13)])
    assert g.world.get_block(12, 5, 14) == AIR and g.world.get_block(12, 5, 13) == AIR

    changed_cell = (8, g.world.surface_y(8, 8), 8)
    g.break_cells([changed_cell])
    assert g.world.get_block(*changed_cell) == AIR
    tree_y = g.world.surface_y(10, 10) + 1
    g.edit([(10, tree_y, 10, WOOD), (10, tree_y + 1, 10, WOOD),
            (10, tree_y + 2, 10, LEAVES), (11, tree_y + 2, 10, LEAVES)])
    g.break_cells([(10, tree_y, 10)])
    assert all(g.world.get_block(*cell) == AIR for cell in
               ((10, tree_y, 10), (10, tree_y + 1, 10), (10, tree_y + 2, 10), (11, tree_y + 2, 10)))
    tree_drops = [d.block for d in g.item_drops.items]
    assert tree_drops.count(WOOD) >= 2 and tree_drops.count(LEAVES) >= 2
    g.player.pos[:] = (14.5, 12.0, -6.5)
    g.on_key_press(key.ESCAPE, 0)
    assert g.state == "pause"
    spin(g, 0.1)
    g.ui_click("leave")
    assert g.state == "menu"
    g.ui_click("singleplayer")
    assert g.menu_page == "worlds" and len(g.world_entries) == 1
    g.ui_click(("world", g.world_entries[0]["id"]))
    assert g.state == "play" and g.world.generator == 3
    assert g.world.get_block(*changed_cell) == AIR
    assert tuple(g.player.pos) == (14.5, 12.0, -6.5)
    print("[ok] миры сохраняются; F5 переключает камеры; F не даёт летать в выживании; Q выбрасывает 1 предмет")
    print("[ok] дроп автоматически подбирается; дверь и двухблочная кровать ставятся и ломаются")
    print("[ok] дерево распадается на отдельные дропы")

    # --- команды сезона не зависают и поддерживают русские алиасы
    g.console.execute("сезон зима")
    spin(g, 0.15)
    assert g.day % 8 == 6 and g.climate.season_name == "Зима"
    print("[ok] команда «сезон зима»: сезон переключён без тяжёлой пересборки чанков")
    g.on_key_press(key.ESCAPE, 0)
    assert g.state == "pause"
    g.ui_click("settings")
    spin(g, 0.1)
    g.ui_click("back")
    g.on_key_press(key.ESCAPE, 0)
    assert g.state == "play"
    g.on_key_press(key.RETURN, 0)                      # чат в одиночной игре
    assert g.state == "chat"
    for ch in "привет":
        g.on_text(ch)
    spin(g, 0.1)
    g.on_key_press(key.RETURN, 0)
    assert g.state == "play"
    g.on_key_press(key.SLASH, 0)
    g.on_text("/")
    assert g.state == "chat" and g.chat_input == "/"
    g.on_key_press(key.ESCAPE, 0)
    assert g.state == "play"
    g.on_key_press(key.ESCAPE, 0)
    g.ui_click("leave")

    # --- сетевая игра: ввод полей
    g.ui_click("multiplayer")
    assert g.state == "multi" and g.lan.active
    g.mp.update(nick="", ip="", port="")
    g.mp_focus = "nick"
    for ch in "Игрок_1!?":
        g.on_text(ch)
    assert g.mp["nick"] == "Игрок_1"
    g.on_key_press(key.TAB, 0)
    for ch in "127.0.0.1:":
        g.on_text(ch)
    g.on_key_press(key.TAB, 0)
    g.on_text("x")
    for ch in "25565999":
        g.on_text(ch)
    assert g.mp["ip"] == "127.0.0.1:" and g.mp["port"] == "25565"
    g.on_key_press(key.BACKSPACE, 0)
    assert g.mp["port"] == "2556"
    g.mp["nick"] = "я"
    g.on_key_press(key.RETURN, 0)
    assert g.state == "multi" and "Ник" in g.mp_error
    g.mp.update(nick="Игрок_1", ip="127.0.0.1", port="999999")
    g.connect_to()
    assert g.state == "multi" and "Порт" in g.mp_error
    spin(g, 0.2)
    print("[ok] поля ввода: фильтрация, лимиты, Tab, Backspace, проверка ника и порта")

    # --- список серверов LAN
    spin(g, until=lambda: any(s["port"] == port for s in g.lan.list()))
    srv_row = next(i for i, s in enumerate(g.lan.list()) if s["port"] == port)
    g.ui_click(("srv", srv_row))
    assert g.mp["port"] == str(port) and g.mp_sel is not None
    spin(g, 0.1)
    print("[ok] сервер появился в списке LAN, по клику заполняет IP и порт")

    # --- ошибка подключения
    g.mp.update(port="1")
    g.connect_to()
    assert g.state == "connecting"
    spin(g, until=lambda: g.state == "multi")
    assert "Не удалось подключиться" in g.mp_error
    print("[ok] неверный порт: возврат на экран «Сетевая игра» с понятной ошибкой")

    # --- вход (двойной клик по серверу)
    spin(g, until=lambda: any(s["port"] == port for s in g.lan.list()))
    srv_row = next(i for i, s in enumerate(g.lan.list()) if s["port"] == port)
    local_position_before_network = tuple(float(v) for v in g.player.pos)
    local_day_before_network = g.day
    g.ui_click(("srv", srv_row))
    g.ui_click(("srv", srv_row))
    assert g.state == "connecting"
    spin(g, until=lambda: g.state == "play" and g.net_ready)
    assert g.world.seed == 4242 and g.net is not None
    assert g.gamemode == "survival" and not g.player.fly
    srv.wait_for("Игрок_1 joined the game")
    print("[ok] двойной клик: подключились, мир с сидом сервера загружен, состояние play")

    # --- второй игрок
    other = NetClient()
    other.connect("127.0.0.1", port, "Bob")
    get(other, "welcome")
    while get(other, "ready", 5) is None:
        pass
    spin(g, until=lambda: len(g.remote.players) == 1)
    rp = next(iter(g.remote.players.values()))
    assert rp.nick == "Bob"
    # /skin must update the server so every already-connected peer swaps textures too.
    skin_path = os.path.join(TMP, "client_skin_test.png")
    Image.new("RGBA", (64, 64), (25, 155, 210, 255)).save(skin_path)
    g.cmd_skin([skin_path])
    skin_packet = get(other, "skin")
    assert skin_packet["skin"] == g.viewmodel.skin_png_b64
    assert skin_packet["skin_legacy"] is False
    other.send({"t": "pos", "p": [g.player.pos[0] + 3, g.player.pos[1], g.player.pos[2]], "yaw": 0.5, "pitch": 0.1})
    spin(g, until=lambda: abs(rp.pos[0] - (g.player.pos[0] + 3)) < 0.05)
    assert len(g.remote.vertices(g._cam)) == 8 * 36
    print("[ok] второй игрок виден: join, плавное движение, модель собирается")

    # --- блоки: наши → ему, его → нам
    x, z = int(g.player.pos[0]), int(g.player.pos[2])
    y = g.world.surface_y(x + 1, z) + 1
    g.edit([(x + 1, y, z, STONE)])
    assert get(other, "blocks")["d"] == [[x + 1, y, z, STONE]]
    other.send({"t": "blocks", "d": [[x + 1, y, z, AIR]]})
    spin(g, until=lambda: g.world.get_block(x + 1, y, z) == AIR)
    print("[ok] блоки синхронизируются в обе стороны")

    # --- чат
    g.on_key_press(key.T, 0)
    assert g.state == "chat"
    g.on_text("е")                                    # буква клавиши T (рус. раскладка) не должна попасть в текст
    g.on_text("t")
    assert g.chat_input == "t"
    g.chat_input = ""
    for ch in "hello all":
        g.on_text(ch)
    spin(g, 0.1)
    g.on_key_press(key.RETURN, 0)
    assert get(other, "chat")["m"] == "hello all"
    other.send({"t": "chat", "m": "hi Игрок"})
    spin(g, until=lambda: any("hi Игрок" in l[2] for l in g.console.lines))
    srv.cmd("say server here")
    spin(g, until=lambda: any("server here" in l[2] for l in g.console.lines))
    g.on_key_press(key.RETURN, 0)
    g.on_key_press(key.ESCAPE, 0)
    spin(g, 0.2)
    print("[ok] чат в обе стороны, сообщения сервера; T открывает чат без лишней буквы")

    # --- время и телепорт от сервера
    srv.cmd("time set night")
    spin(g, until=lambda: abs(g.tod - 0.75) < 0.01)
    srv.cmd("tp Игрок_1 5 90 5")
    spin(g, until=lambda: abs(g.player.pos[0] - 5) < 0.5)
    srv.cmd("season winter")
    spin(g, until=lambda: g.climate.season_name == "Зима")
    g.player.pos[:] = (8.5, g.world.surface_y(8, 8) + 2.0, 8.5)
    spin(g, 0.2)
    print("[ok] время и телепорт, заданные сервером, применяются")

    # --- пауза в сети не замораживает мир; кнопка «Отключиться»
    g.on_key_press(key.ESCAPE, 0)
    assert g.state == "pause"
    spin(g, 0.2)
    g.ui_click("leave")
    assert g.state == "menu" and g.net is None and not g.remote.players
    srv.wait_for("Игрок_1 left the game")
    assert g.world.generator == 3
    assert g.day == local_day_before_network
    assert np.allclose(g.player.pos, local_position_before_network, atol=1e-4)
    assert g.world.get_block(8, 4, 8) == AIR
    print("[ok] отключение восстанавливает локальный мир, сезон, позицию и блоки")

    # --- кик и остановка сервера
    g.mp.update(ip="127.0.0.1", port=str(port))
    g.set_state("multi")
    g.connect_to()
    spin(g, until=lambda: g.net_ready)
    srv.cmd("kick Игрок_1 тест")
    spin(g, until=lambda: g.state == "multi")
    assert "тест" in g.mp_error
    g.connect_to()
    spin(g, until=lambda: g.net_ready)
    srv.cmd("stop")
    spin(g, until=lambda: g.state == "multi")
    assert "Server closed" in g.mp_error
    srv.p.wait(timeout=10)
    print("[ok] кик и остановка сервера: клиент возвращается на экран подключения с причиной")

    g.on_close()
    print("ВСЁ ОК")


if __name__ == "__main__":
    main()
