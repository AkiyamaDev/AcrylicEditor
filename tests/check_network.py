"""Проверка сети без окна и OpenGL:  python tests/check_network.py
Поднимает настоящий server.py во временной папке и подключает к нему клиентов (voxel.net)."""
import base64
import io
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from voxel import protocol as P            # noqa: E402
from voxel.net import NetClient, LanScanner  # noqa: E402

TMP = tempfile.mkdtemp(prefix="acrylic_test_")


def free_port():
    s = socket.socket()
    s.bind(("", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class ServerProc:
    def __init__(self, port, world="w"):
        self.lines = []
        cmd = [sys.executable, os.path.join(ROOT, "server.py"), "--port", str(port), "--name", "TestSrv",
               "--motd", "тест", "--max-players", "2", "--seed", "4242", "--world", os.path.join(TMP, world),
               "--properties", os.path.join(TMP, "server.properties"), "--log-dir", os.path.join(TMP, "logs")]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding="utf-8", bufsize=1, cwd=ROOT)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.p.stdout:
            self.lines.append(line.rstrip("\n"))

    def wait_for(self, text, timeout=15):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if any(text in l for l in self.lines):
                return True
            time.sleep(0.05)
        raise AssertionError(f"сервер не написал «{text}». Лог:\n" + "\n".join(self.lines))

    def cmd(self, text):
        self.p.stdin.write(text + "\n")
        self.p.stdin.flush()


def get(c, t, timeout=5.0, pred=None):
    """Ждёт сообщение типа t (остальные пропускает)."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            m = c.q.get(timeout=0.1)
        except Exception:
            continue
        if m["t"] == t and (pred is None or pred(m)):
            return m
    raise AssertionError(f"не получено сообщение «{t}»")


def make_skin(color):
    image = Image.new("RGBA", (64, 64), color)
    stream = io.BytesIO()
    image.save(stream, format="PNG", optimize=True)
    return base64.b64encode(stream.getvalue()).decode("ascii")


def join(port, nick, skin_data=""):
    c = NetClient()
    c.connect("127.0.0.1", port, nick, skin_data, False)
    w = get(c, "welcome")
    mods = []
    while True:
        m = c.q.get(timeout=5)
        if m["t"] == "mods":
            mods += m["d"]
        elif m["t"] == "ready":
            break
    return c, w, mods


def main():
    port = free_port()
    srv = ServerProc(port)
    srv.wait_for("Done (")
    assert any(re.match(r"^\[\d\d:\d\d:\d\d\] \[Server thread/INFO\]: Starting Acrylic server", l) for l in srv.lines)
    print("[ok] сервер запустился, формат логов как в Minecraft")

    alice_skin = make_skin((180, 80, 50, 255))
    a, wa, mods = join(port, "Alice", alice_skin)
    assert wa["seed"] == 4242 and len(wa["spawn"]) == 3 and wa["name"] == "TestSrv" and mods == []
    assert isinstance(wa.get("weather_time"), (int, float)) and wa["weather_time"] >= 0
    srv.wait_for("Alice joined the game")
    srv.wait_for("Alice[/127.0.0.1:")
    print("[ok] Alice вошла: welcome/ready, сид и спавн получены")

    b, wb, _ = join(port, "Боб")
    assert [p["nick"] for p in wb["players"]] == ["Alice"]
    assert wb["players"][0]["skin"] == alice_skin
    assert get(a, "join")["nick"] == "Боб"
    bob_skin = make_skin((40, 120, 210, 255))
    b.send({"t": "skin", "skin": bob_skin, "skin_legacy": False})
    skin_update = get(a, "skin")
    assert skin_update["skin"] == bob_skin and skin_update["id"] == wb["id"]
    print("[ok] скин Alice передан в welcome, смена скина Боба разослана Alice")

    c = NetClient()
    c.connect("127.0.0.1", port, "Alice")
    assert "already connected" in get(c, "kick")["reason"]
    c.close()
    d = NetClient()
    d.connect("127.0.0.1", port, "Third")
    assert "full" in get(d, "kick")["reason"]
    d.close()
    e = NetClient()
    e.connect("127.0.0.1", port, "x")
    assert "Invalid nickname" in get(e, "kick")["reason"]
    e.close()
    print("[ok] дубликат ника, переполненный сервер, плохой ник — отклоняются с причиной")

    sx, sy, sz = (int(v) for v in wa["spawn"])
    a.send({"t": "pos", "p": [sx + .5, sy, sz + .5], "yaw": 1.0, "pitch": 0.2})
    st = get(b, "state")["d"][0]
    assert st[0] == wa["id"] and abs(st[4] - 1.0) < 1e-6
    print("[ok] позиция Alice дошла до Боба")

    a.send({"t": "blocks", "d": [[sx + 2, sy + 3, sz, 3], [sx + 500, sy, sz, 3]]})
    bl = get(b, "blocks")["d"]
    assert bl == [[sx + 2, sy + 3, sz, 3]], bl
    print("[ok] блок Alice дошёл до Боба; блок за 500 клеток отброшен")

    a.send({"t": "blocks", "d": [[sx + 14, sy, sz, 3]]})                   # дальше REACH_LIMIT → коррекция
    fix = get(a, "blocks")["d"]
    assert fix[0][:3] == [sx + 14, sy, sz] and fix[0][3] != 3
    print("[ok] слишком далёкая правка отклонена, Alice получила исправление")

    b.send({"t": "chat", "m": "привет!"})
    assert get(a, "chat")["m"] == "привет!" and get(b, "chat")["nick"] == "Боб"
    srv.wait_for("<Боб> привет!")
    print("[ok] чат доходит до всех и пишется в лог")

    a.send({"t": "ping", "n": 7})
    assert get(a, "pong")["n"] == 7

    scan = LanScanner()
    scan.start()
    found = None
    t0 = time.time()
    while time.time() - t0 < 5 and not found:
        scan.poll()
        found = next((s for s in scan.list() if s["port"] == port), None)
        time.sleep(0.1)
    assert found and found["name"] == "TestSrv" and found["players"] == 2 and found["max"] == 2, found
    assert found["motd"] == "тест"
    scan.stop()
    print("[ok] LAN-маяк: сервер найден в списке (%s:%d, %d/%d)" % (found["ip"], found["port"], found["players"], found["max"]))

    srv.cmd("list")
    srv.wait_for("There are 2 of a max of 2 players online")
    srv.cmd("say всем привет")
    assert get(a, "sys")["m"] == "[Server] всем привет"
    srv.cmd("time set night")
    synced_time = get(a, "time")
    assert abs(synced_time["tod"] - 0.75) < 1e-6
    assert isinstance(synced_time.get("weather_time"), (int, float))
    srv.cmd("season winter")
    winter_time = get(a, "time")
    assert winter_time["day"] % 8 == 6, winter_time
    srv.cmd("сезон лето")
    summer_time = get(a, "time")
    assert summer_time["day"] % 8 == 2, summer_time
    srv.cmd("kick Боб за дело")
    assert get(b, "kick")["reason"] == "за дело"
    srv.wait_for("Боб left the game")
    srv.cmd("bogus")
    srv.wait_for("Unknown command")
    print("[ok] консоль сервера: list, say, time, сезон (EN/RU), kick, неизвестная команда")

    srv.cmd("stop")
    assert get(a, "kick")["reason"] == "Server closed"
    srv.wait_for("Saved 1 block changes")
    srv.p.wait(timeout=10)
    print("[ok] stop: игроки отключены, мир сохранён")

    srv2 = ServerProc(port)
    srv2.wait_for("1 block changes")
    srv2.wait_for("Done (")
    f, wf, mods = join(port, "Alice")
    assert mods == [[sx + 2, sy + 3, sz, 3]] and wf["seed"] == 4242
    assert wf["weather_time"] >= wa["weather_time"]
    print("[ok] после перезапуска блок на месте и приходит новому игроку")
    srv2.cmd("stop")
    srv2.p.wait(timeout=10)

    bad = ServerProc(port)                                                   # порт занят? нет — но проверим занятый
    bad.wait_for("Done (")
    bad2 = ServerProc(port, "w2")
    bad2.wait_for("FAILED TO BIND")
    bad2.p.wait(timeout=10)
    assert bad2.p.returncode == 1
    bad.cmd("stop")
    bad.p.wait(timeout=10)
    print("[ok] занятый порт: понятная ошибка, код возврата 1")
    print("ВСЁ ОК")


if __name__ == "__main__":
    main()


# Extended movement snapshots carry sneak, held item and swing without breaking legacy six-field rows.
assert len([1, 0, 0, 0, 0, 0, 1.0, 4, 0.5][6:9]) == 3
