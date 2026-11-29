#!/usr/bin/env python3
"""Acrylic — выделенный сервер (консоль в стиле Minecraft).

    python server.py                       # настройки из server.properties (создаётся при первом запуске)
    python server.py --port 25565 --name "Мой сервер" --max-players 8

Команды вводятся прямо в эту консоль: help, list, say, kick, tp, time, seed, save-all, stop.
Нужен только numpy (pyglet/moderngl серверу не нужны)."""
import argparse
import base64
import asyncio
import gzip
import json
import logging
import math
import os
import random
import shutil
import socket
import sys
import threading
import time
import uuid
from datetime import date

ROOT = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) \
       else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

try:
    from voxel import protocol as P
    from voxel.blocks import NB, WATER, LAVA, AIR
    from voxel.fluids import FluidSimulation
    from voxel.config import DAY_LENGTH, H, SEED
    from voxel.world import World, PLAINS_GENERATOR as GENERATOR
except ImportError as _e:
    sys.exit(f"Не хватает зависимости: {_e}\nУстановите её командой:  py -m pip install numpy")

log = logging.getLogger("acrylic")

REACH_LIMIT = 12.0            # дальше этого от игрока блоки менять нельзя
BATCH = 2000                  # блоков в одном сообщении при загрузке мира

PROPS_DEFAULT = {
    "server-name": "Acrylic Server",
    "motd": "A LAN game",
    "server-port": str(P.DEFAULT_PORT),
    "max-players": "8",
    "level-name": "world",
    "level-seed": "",
    "lan-broadcast": "true",
}


# ---------------------------------------------------------------- логи как в Minecraft
class McFormatter(logging.Formatter):
    COLORS = {logging.WARNING: "\033[33m", logging.ERROR: "\033[31m", logging.CRITICAL: "\033[1;31m"}

    def __init__(self, color):
        super().__init__("[%(asctime)s] [%(threadName)s/%(levelname)s]: %(message)s", "%H:%M:%S")
        self.color = color

    def format(self, record):
        s = super().format(record)
        c = self.COLORS.get(record.levelno) if self.color else None
        return f"{c}{s}\033[0m" if c else s


def setup_logging(log_dir):
    logging.addLevelName(logging.WARNING, "WARN")
    logging.addLevelName(logging.CRITICAL, "FATAL")
    threading.current_thread().name = "Server thread"
    log.setLevel(logging.DEBUG)
    log.propagate = False
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    if sys.platform == "win32":
        os.system("")                                   # включает ANSI-цвета в консоли Windows 10+
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(McFormatter(sys.stdout.isatty()))
    log.addHandler(sh)
    try:
        os.makedirs(log_dir, exist_ok=True)
        path = os.path.join(log_dir, "server-latest.log")
        if os.path.isfile(path) and os.path.getsize(path) > 0:        # предыдущий лог → server-ГГГГ-ММ-ДД-N.log.gz
            n = 1
            while os.path.exists(os.path.join(log_dir, f"server-{date.today()}-{n}.log.gz")):
                n += 1
            with open(path, "rb") as src, gzip.open(os.path.join(log_dir, f"server-{date.today()}-{n}.log.gz"), "wb") as dst:
                shutil.copyfileobj(src, dst)
        fh = logging.FileHandler(path, "w", encoding="utf-8")
        fh.setFormatter(McFormatter(False))
        log.addHandler(fh)
    except OSError as e:
        log.warning("Cannot write log file: %s", e)


# ---------------------------------------------------------------- server.properties
def load_props(path):
    props = dict(PROPS_DEFAULT)
    if not os.path.isfile(path):
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("#Acrylic server properties\n")
                f.writelines(f"{k}={v}\n" for k, v in PROPS_DEFAULT.items())
            log.info("Created %s with default settings", os.path.basename(path))
        except OSError:
            pass
        return props
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, _, v = line.partition("=")
                    if k.strip() in props:
                        props[k.strip()] = v.strip()
    except OSError as e:
        log.warning("Cannot read properties: %s", e)
    return props


# ---------------------------------------------------------------- игроки
class Peer:
    def __init__(self, pid, nick, reader, writer, addr, pos, skin="", skin_legacy=False):
        self.id, self.nick, self.reader, self.writer, self.addr = pid, nick, reader, writer, addr
        self.skin = skin or ""
        self.skin_legacy = bool(skin_legacy)
        self.pos = list(pos)
        self.yaw = self.pitch = 0.0
        self.sneak = 0.0
        self.held = 0
        self.swing = 0.0
        self.moved = False
        self.leave_reason = "Disconnected"
        self.chat_times = []
        self.health = 20.0
        self.last_attack = 0.0

    def send(self, msg):
        w = self.writer
        if w.is_closing():
            return
        w.write(P.encode(msg))
        if w.transport.get_write_buffer_size() > 64_000_000:        # клиент не читает — отключаем
            self.leave_reason = "Timed out"
            w.transport.abort()


class Server:
    def __init__(self, cfg, loop):
        self.cfg, self.loop = cfg, loop
        self.name, self.motd, self.port = cfg["name"], cfg["motd"], cfg["port"]
        self.max_players = cfg["max_players"]
        self.level_dir = os.path.join(ROOT, cfg["level"])
        self.level_path = os.path.join(self.level_dir, "level.dat")
        self.sid = uuid.uuid4().hex[:8]
        self.players: dict[int, Peer] = {}
        self.next_id = 1
        self.mods: dict[tuple, int] = {}
        self.tod, self.tod_run = 0.12, True
        self.day = 0
        self.weather_time = 0.0
        self.stop_event = asyncio.Event()
        self.server = None
        self.tasks = []
        self.stopped = False
        self.seed = SEED
        self.world = None
        self.fluids = None
        self.spawn = (8.5, 40.0, 8.5)

    # ------------------------------------------------------------ мир
    def load_level(self):
        data = None
        if os.path.isfile(self.level_path):
            try:
                with gzip.open(self.level_path, "rt", encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError) as e:
                log.error("Failed to load level: %s", e)
        if data:
            self.seed = int(data["seed"])
            self.tod = float(data.get("tod", self.tod))
            self.day = int(data.get("day", 0))
            self.tod_run = bool(data.get("run", True))
            try:
                saved_weather_time = float(data.get("weather_time", 0.0))
                self.weather_time = (saved_weather_time if math.isfinite(saved_weather_time)
                                     and saved_weather_time >= 0.0 else 0.0)
            except (TypeError, ValueError, OverflowError):
                self.weather_time = 0.0
            if self.cfg["seed"] is not None and self.cfg["seed"] != self.seed:
                log.warning("Ignoring level-seed %s: the world already has seed %s", self.cfg["seed"], self.seed)
        else:
            self.seed = self.cfg["seed"] if self.cfg["seed"] is not None else random.randint(1, 999_999)
        self.world = World(self.seed, int(data.get("generator", 1)) if data else GENERATOR)
        for x, y, z, b in (data or {}).get("mods", []):
            self.mods[(x, y, z)] = b
            self.world.set_block(x, y, z, b)
        self.fluids = FluidSimulation(self.world)
        for (x, y, z), b in self.mods.items():
            if b in (WATER, LAVA):
                self.fluids.activate(x, y, z, b)
        sx, sz = 8, 8
        self.spawn = (sx + 0.5, self.world.surface_y(sx, sz) + 1.0, sz + 0.5)
        log.info("Loaded level \"%s\" (seed: %d, %d block changes)", self.cfg["level"], self.seed, len(self.mods))

    def prepare_spawn(self):
        chunks = [(cx, cz) for cx in range(-3, 4) for cz in range(-3, 4)]
        shown = -1
        for i, (cx, cz) in enumerate(chunks):
            self.world.get_chunk(cx, cz)
            pct = (i + 1) * 100 // len(chunks) // 25 * 25
            if pct != shown:
                shown = pct
                log.info("Preparing spawn area: %d%%", pct)

    def save(self):
        try:
            os.makedirs(self.level_dir, exist_ok=True)
            tmp = self.level_path + ".tmp"
            with gzip.open(tmp, "wt", encoding="utf-8") as f:
                json.dump({"seed": self.seed, "tod": self.tod, "day": self.day, "run": self.tod_run,
                           "weather_time": self.weather_time,
                           "generator": self.world.generator,
                           "mods": [[x, y, z, b] for (x, y, z), b in self.mods.items()]}, f, separators=(",", ":"))
            os.replace(tmp, self.level_path)
            return True
        except OSError as e:
            log.error("Failed to save level: %s", e)
            return False

    # ------------------------------------------------------------ рассылка
    def broadcast(self, msg, exclude=None):
        data = P.encode(msg)
        for p in self.players.values():
            if p is not exclude and not p.writer.is_closing():
                p.writer.write(data)

    def say(self, text):
        log.info(text)
        self.broadcast({"t": "sys", "m": text})

    # ------------------------------------------------------------ подключения
    def check_login(self, hello):
        nick = hello.get("nick")
        if hello.get("proto") != P.PROTOCOL:
            return f"Incompatible client! Server protocol is {P.PROTOCOL} (Acrylic {P.VERSION})"
        if not P.valid_nick(nick):
            return "Invalid nickname (2-16 characters: letters, digits, _)"
        if any(p.nick.lower() == nick.lower() for p in self.players.values()):
            return "A player with that nickname is already connected"
        if len(self.players) >= self.max_players:
            return "The server is full!"
        return None

    async def handle(self, reader, writer):
        addr = writer.get_extra_info("peername") or ("?", 0)
        sock = writer.get_extra_info("socket")
        if sock is not None:
            try:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
        peer = None
        try:
            try:
                hello = P.decode(await asyncio.wait_for(reader.readline(), 10))
                if hello["t"] != "hello":
                    raise ValueError("handshake")
            except (asyncio.TimeoutError, ValueError, asyncio.LimitOverrunError, KeyError):
                log.info("/%s:%s lost connection: Bad handshake", *addr[:2])
                return
            err = self.check_login(hello)
            if err:
                writer.write(P.encode({"t": "kick", "reason": err}))
                log.info("Disconnecting /%s:%s: %s", addr[0], addr[1], err)
                return

            skin = P.sanitize_skin_png(hello.get("skin", ""))
            peer = Peer(self.next_id, hello["nick"], reader, writer, addr, self.spawn,
                        skin=skin, skin_legacy=bool(hello.get("skin_legacy", False)))
            self.next_id += 1
            others = [{"id": p.id, "nick": p.nick, "p": [round(v, 2) for v in p.pos],
                       "yaw": p.yaw, "pitch": p.pitch, "skin": p.skin, "skin_legacy": p.skin_legacy}
                      for p in self.players.values()]
            peer.send({"t": "welcome", "id": peer.id, "seed": self.seed, "spawn": list(self.spawn),
                       "generator": self.world.generator, "day": self.day,
                       "tod": self.tod, "run": self.tod_run, "weather_time": self.weather_time,
                       "name": self.name, "motd": self.motd,
                       "players": others, "mods": len(self.mods)})
            items = [[x, y, z, b] for (x, y, z), b in self.mods.items()]
            for i in range(0, len(items), BATCH):
                peer.send({"t": "mods", "d": items[i:i + BATCH]})
                await writer.drain()
            peer.send({"t": "ready"})
            self.players[peer.id] = peer
            log.info("%s[/%s:%s] logged in with entity id %d at (%.1f, %.1f, %.1f)",
                     peer.nick, addr[0], addr[1], peer.id, *self.spawn)
            log.info("%s joined the game", peer.nick)
            self.broadcast({"t": "join", "id": peer.id, "nick": peer.nick, "p": list(self.spawn),
                            "yaw": 0.0, "pitch": 0.0, "skin": peer.skin,
                            "skin_legacy": peer.skin_legacy}, exclude=peer)

            while True:
                line = await asyncio.wait_for(reader.readline(), 30)
                if not line:
                    break
                try:
                    self.on_message(peer, P.decode(line))
                except (KeyError, TypeError, ValueError, IndexError):
                    log.debug("Bad packet from %s", peer.nick)
        except asyncio.TimeoutError:
            if peer:
                peer.leave_reason = "Timed out"
        except (ConnectionError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ValueError):
            pass
        except Exception:
            log.exception("Unhandled error in connection handler")
        finally:
            if peer is not None and self.players.pop(peer.id, None) is not None:
                log.info("%s lost connection: %s", peer.nick, peer.leave_reason)
                log.info("%s left the game", peer.nick)
                self.broadcast({"t": "leave", "id": peer.id, "nick": peer.nick})
            try:
                writer.close()
            except OSError:
                pass

    # ------------------------------------------------------------ сообщения клиентов
    def on_message(self, peer, msg):
        t = msg["t"]
        if t == "pos":
            x, y, z = (float(v) for v in msg["p"][:3])
            if all(math.isfinite(v) and abs(v) < 3e7 for v in (x, y, z)):
                peer.pos = [x, y, z]
                peer.yaw, peer.pitch = float(msg.get("yaw", 0.0)), float(msg.get("pitch", 0.0))
                peer.sneak = max(0.0, min(1.0, float(msg.get("sneak", 0.0))))
                peer.held = max(0, min(255, int(msg.get("held", 0))))
                peer.swing = max(0.0, min(1.0, float(msg.get("swing", 0.0))))
                peer.moved = True
        elif t == "blocks":
            self.on_blocks(peer, msg["d"])
        elif t == "drop":
            try:
                block = int(msg.get("block", 0))
                pos = [float(v) for v in msg.get("pos", [])[:3]]
                vel = [float(v) for v in msg.get("vel", [])[:3]]
                if 0 < block < 256 and len(pos) == 3 and len(vel) == 3 and all(math.isfinite(v) for v in pos + vel):
                    if sum((pos[i] - peer.pos[i]) ** 2 for i in range(3)) <= 16.0:
                        self.broadcast({"t": "drop", "block": block, "pos": pos, "vel": vel}, exclude=peer)
            except (TypeError, ValueError, OverflowError):
                pass
        elif t == "chat":
            self.on_chat(peer, str(msg["m"]))
        elif t == "attack":
            self.on_attack(peer, msg.get("target"))
        elif t == "skin":
            skin = P.sanitize_skin_png(msg.get("skin", ""))
            # Empty string is valid and switches a player back to the built-in skin.
            if msg.get("skin", "") and not skin:
                return
            peer.skin = skin
            peer.skin_legacy = bool(msg.get("skin_legacy", False))
            self.broadcast({"t": "skin", "id": peer.id, "skin": peer.skin,
                            "skin_legacy": peer.skin_legacy}, exclude=peer)
        elif t == "ping":
            peer.send({"t": "pong", "n": msg.get("n")})

    def on_attack(self, attacker, target_id):
        """Server-authoritative melee hit: short cooldown, range and ray/AABB checks."""
        try:
            target_id = int(target_id)
        except (TypeError, ValueError):
            return
        target = self.players.get(target_id)
        now = time.monotonic()
        if target is None or target is attacker or now - attacker.last_attack < 0.42:
            return
        attacker.last_attack = now
        if sum((attacker.pos[i] - target.pos[i]) ** 2 for i in range(3)) > 5.0 ** 2:
            return
        yaw, pitch = attacker.yaw, attacker.pitch
        direction = (math.sin(yaw) * math.cos(pitch), math.sin(pitch), -math.cos(yaw) * math.cos(pitch))
        origin = (attacker.pos[0], attacker.pos[1] + 1.62, attacker.pos[2])
        lo = (target.pos[0] - 0.32, target.pos[1] + 0.05, target.pos[2] - 0.32)
        hi = (target.pos[0] + 0.32, target.pos[1] + 1.82, target.pos[2] + 0.32)
        tmin, tmax = 0.0, 4.5
        for axis in range(3):
            d = direction[axis]
            if abs(d) < 1e-8:
                if origin[axis] < lo[axis] or origin[axis] > hi[axis]:
                    return
            else:
                a, b = (lo[axis] - origin[axis]) / d, (hi[axis] - origin[axis]) / d
                if a > b:
                    a, b = b, a
                tmin, tmax = max(tmin, a), min(tmax, b)
                if tmin > tmax:
                    return
        # Blocks occlude melee hits; clients cannot damage through walls.
        if self.world is not None:
            block_hit, _ = self.world.raycast(origin, direction, 4.5)
            if block_hit is not None:
                block_dist = math.sqrt(sum((block_hit[i] + 0.5 - origin[i]) ** 2 for i in range(3)))
                if block_dist + 0.25 < tmin:
                    return
        target.health = max(0.0, target.health - 2.0)
        respawn = target.health <= 0.0
        if respawn:
            target.health = 20.0
            target.pos = list(self.spawn)
        self.broadcast({"t": "damage", "target": target.id, "attacker": attacker.id,
                        "health": target.health, "respawn": respawn,
                        "p": list(target.pos)})
        attacker.send({"t": "sys", "m": f"Попадание по {target.nick}: {int(target.health)} HP"})

    def on_blocks(self, peer, items):
        px, py, pz = peer.pos
        ok, fix = [], []
        for it in items[:5000]:
            x, y, z, b = (int(v) for v in it[:4])
            near = (x + 0.5 - px) ** 2 + (y + 0.5 - py) ** 2 + (z + 0.5 - pz) ** 2
            if near > 64 * 64:
                continue                                             # явный мусор — молча игнорируем
            if not (0 < y < H and 0 <= b < NB and near <= REACH_LIMIT ** 2):
                fix.append([x, y, z, self.world.get_block(x, y, z)])
                continue
            if self.world.get_block(x, y, z) == b:
                continue
            self.world.set_block(x, y, z, b)
            self.mods[(x, y, z)] = b
            if b in (WATER, LAVA):
                self.fluids.activate(x, y, z, b)
            elif b == AIR:
                self.fluids.seed_near(x, y, z)
            ok.append([x, y, z, b])
        if ok:
            self.broadcast({"t": "blocks", "d": ok}, exclude=peer)
        if fix:
            peer.send({"t": "blocks", "d": fix})

    def apply_fluid_changes(self, changes):
        """Apply fluid movement on the authoritative server and replicate it to clients."""
        valid = []
        for x, y, z, block in changes:
            if 0 < int(y) < H and 0 <= int(block) < NB:
                x, y, z, block = int(x), int(y), int(z), int(block)
                if self.world.get_block(x, y, z) != block:
                    valid.append((x, y, z, block))
        if not valid:
            return
        self.world.set_blocks(valid)
        payload = []
        for x, y, z, block in valid:
            self.mods[(x, y, z)] = block
            payload.append([x, y, z, block])
            if block in (WATER, LAVA):
                self.fluids.activate(x, y, z, block)
        self.broadcast({"t": "blocks", "d": payload})

    def on_chat(self, peer, text):
        text = "".join(ch for ch in text if ch.isprintable()).strip()[:200]
        now = time.monotonic()
        peer.chat_times = [t for t in peer.chat_times if now - t < 4.0]
        if not text or len(peer.chat_times) >= 5:
            return
        peer.chat_times.append(now)
        log.info("<%s> %s", peer.nick, text)
        self.broadcast({"t": "chat", "nick": peer.nick, "m": text})

    # ------------------------------------------------------------ фоновые циклы
    async def tick_loop(self):
        last, n = time.monotonic(), 0
        while not self.stopped:
            await asyncio.sleep(0.05)
            now = time.monotonic()
            dt, last, n = now - last, now, n + 1
            # Погодные фронты идут по реальному времени даже при остановленных сутках.
            self.weather_time += dt
            if self.fluids is not None:
                self.fluids.update(dt, self.apply_fluid_changes, budget=24)
            if self.tod_run:
                cycle = self.tod + dt / DAY_LENGTH
                self.day += int(cycle)
                self.tod = cycle % 1.0
            moved = [p for p in self.players.values() if p.moved]
            if moved:
                states = [[p.id, round(p.pos[0], 2), round(p.pos[1], 2), round(p.pos[2], 2),
                           round(p.yaw, 3), round(p.pitch, 3), round(p.sneak, 2), p.held, round(p.swing, 2)] for p in moved]
                for p in moved:
                    p.moved = False
                for peer in self.players.values():
                    d = [s for s in states if s[0] != peer.id]
                    if d:
                        peer.send({"t": "state", "d": d})
            if n % 200 == 0:
                self.send_time()
            if n % 6000 == 0:
                self.save()

    def send_time(self):
        self.broadcast({"t": "time", "day": self.day, "tod": self.tod, "run": self.tod_run,
                        "weather_time": self.weather_time})

    async def beacon_loop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.setblocking(False)
        targets, n = P.broadcast_targets(), 0
        try:
            while not self.stopped:
                data = P.make_beacon({"sid": self.sid, "name": self.name, "motd": self.motd, "port": self.port,
                                      "players": len(self.players), "max": self.max_players,
                                      "proto": P.PROTOCOL, "ver": P.VERSION})
                for host in targets:
                    try:
                        sock.sendto(data, (host, P.BEACON_PORT))
                    except OSError:
                        pass
                n += 1
                if n % 20 == 0:
                    targets = P.broadcast_targets()
                await asyncio.sleep(1.5)
        finally:
            sock.close()

    # ------------------------------------------------------------ консоль
    def console_thread(self):
        threading.current_thread().name = "Server console"
        while True:
            try:
                line = input()
            except (EOFError, KeyboardInterrupt, OSError):
                return
            self.loop.call_soon_threadsafe(self.run_command, line)

    def find(self, nick):
        for p in self.players.values():
            if p.nick.lower() == nick.lower():
                return p
        return None

    def run_command(self, line):
        parts = line.strip().lstrip("/").split()
        if not parts:
            return
        cmd, a = parts[0].lower(), parts[1:]
        if cmd == "?":
            cmd = "help"
        if cmd == "сезон":
            cmd = "season"
        try:
            fn = getattr(self, "cmd_" + cmd.replace("-", "_"), None)
            if fn is None:
                log.info("Unknown command. Type \"help\" for help.")
            else:
                fn(a)
        except (ValueError, IndexError):
            log.info("Incorrect argument for command. Type \"help\" for help.")

    def cmd_help(self, a):
        for s in ("help                       show this list",
                  "list                       list online players",
                  "say <message>              broadcast a message",
                  "kick <player> [reason]     kick a player",
                  "tp <player> <x> <y> <z>    teleport a player (or: tp <player> <target>)",
                  "time set <day|night|noon|midnight|sunrise|sunset|0-24>",
                  "time stop | time resume    freeze / unfreeze the day cycle",
                  "season <spring|summer|autumn|winter>  set the world season",
                  "season <весна|лето|осень|зима>          сезон мира",
                  "seed                       show the world seed",
                  "save-all                   save the world",
                  "stop                       stop the server"):
            log.info(s)

    def cmd_list(self, a):
        names = ", ".join(p.nick for p in self.players.values())
        log.info("There are %d of a max of %d players online: %s", len(self.players), self.max_players, names)

    def cmd_say(self, a):
        if a:
            self.say("[Server] " + " ".join(a))

    def cmd_kick(self, a):
        p = self.find(a[0])
        if p is None:
            log.info("No player was found")
            return
        reason = " ".join(a[1:]) or "Kicked by an operator"
        p.leave_reason = f"Kicked: {reason}"
        p.send({"t": "kick", "reason": reason})
        p.writer.close()
        log.info("Kicked %s: %s", p.nick, reason)

    def cmd_tp(self, a):
        p = self.find(a[0])
        if p is None:
            log.info("No player was found")
            return
        if len(a) >= 4:
            pos = [float(v) for v in a[1:4]]
        else:
            t = self.find(a[1])
            if t is None:
                log.info("No player was found")
                return
            pos = list(t.pos)
        p.pos = pos
        p.send({"t": "tp", "p": pos})
        log.info("Teleported %s to %.1f, %.1f, %.1f", p.nick, *pos)

    def cmd_time(self, a):
        presets = {"day": 0.25, "noon": 0.25, "night": 0.75, "midnight": 0.75, "sunset": 0.5, "sunrise": 0.0}
        if a[0] == "stop":
            self.tod_run = False
        elif a[0] in ("resume", "start"):
            self.tod_run = True
        elif a[0] == "set":
            v = a[1].lower()
            self.tod = presets[v] if v in presets else ((float(v) - 6) % 24) / 24
        else:
            raise ValueError
        self.send_time()
        log.info("Time is now %02d:%02d%s", int((self.tod * 24 + 6) % 24), int(self.tod * 24 * 60) % 60,
                 "" if self.tod_run else " (stopped)")

    def cmd_season(self, a):
        aliases = {"spring": 0, "весна": 0, "summer": 1, "лето": 1,
                   "autumn": 2, "осень": 2, "fall": 2, "winter": 3, "зима": 3}
        if not a or a[0].lower() not in aliases:
            log.info("Season: use season spring|summer|autumn|winter (весна|лето|осень|зима)")
            return
        index = aliases[a[0].lower()]
        # Сезон меняет только календарь. Не перестраиваем чанки и не трогаем GL.
        self.day = (self.day // 8) * 8 + 2 * index
        self.send_time()
        log.info("Season set: %s", ("Spring", "Summer", "Autumn", "Winter")[index])

    def cmd_seed(self, a):
        log.info("Seed: [%d]", self.seed)

    def cmd_save_all(self, a):
        log.info("Saving the game (this may take a moment!)")
        if self.save():
            log.info("Saved the game")

    def cmd_stop(self, a):
        self.stop_event.set()

    # ------------------------------------------------------------ жизненный цикл
    async def run(self):
        t0 = time.monotonic()
        log.info("Starting Acrylic server on *:%d", self.port)
        log.info("Server name: \"%s\", MOTD: \"%s\", max players: %d", self.name, self.motd, self.max_players)
        log.info("Preparing level \"%s\"", self.cfg["level"])
        self.load_level()
        self.prepare_spawn()
        try:
            self.server = await asyncio.start_server(self.handle, host="0.0.0.0", port=self.port, limit=P.MAX_LINE)
        except OSError as e:
            log.critical("**** FAILED TO BIND TO PORT %d!", self.port)
            log.critical("The exception was: %s", e)
            log.critical("Perhaps a server is already running on that port?")
            self.stopped = True
            return 1
        ips = P.local_ips()
        log.info("Server addresses: %s", ", ".join(f"{ip}:{self.port}" for ip in (ips or ["127.0.0.1"])))
        self.tasks.append(asyncio.ensure_future(self.tick_loop()))
        if self.cfg["lan"]:
            self.tasks.append(asyncio.ensure_future(self.beacon_loop()))
            log.info("Broadcasting this server on the local network (UDP %d)", P.BEACON_PORT)
        threading.Thread(target=self.console_thread, daemon=True).start()
        log.info("Done (%.3fs)! For help, type \"help\"", time.monotonic() - t0)
        await self.stop_event.wait()
        return 0

    async def shutdown(self):
        if self.stopped and self.server is None:
            return
        self.stopped = True
        log.info("Stopping the server")
        for p in list(self.players.values()):
            p.leave_reason = "Server closed"
            p.send({"t": "kick", "reason": "Server closed"})
            try:
                await p.writer.drain()
            except (OSError, ConnectionError):
                pass
            p.writer.close()
        if self.server is not None:
            self.server.close()
        for t in self.tasks:
            t.cancel()
        await asyncio.sleep(0.1)
        log.info("Saving worlds")
        if self.save():
            log.info("Saved %d block changes", len(self.mods))


def parse_args():
    ap = argparse.ArgumentParser(description="Acrylic dedicated server")
    ap.add_argument("--port", type=int, help=f"TCP-порт (по умолчанию {P.DEFAULT_PORT})")
    ap.add_argument("--name", help="название сервера в списке")
    ap.add_argument("--motd", help="описание под названием")
    ap.add_argument("--max-players", type=int, help="максимум игроков")
    ap.add_argument("--seed", type=int, help="сид нового мира")
    ap.add_argument("--world", help="папка мира (по умолчанию world)")
    ap.add_argument("--properties", default=os.path.join(ROOT, "server.properties"))
    ap.add_argument("--log-dir", default=os.path.join(ROOT, "logs"))
    ap.add_argument("--no-lan", action="store_true", help="не рассылать маяк для списка серверов в LAN")
    return ap.parse_args()


def main():
    args = parse_args()
    setup_logging(args.log_dir)
    log.info("Starting Acrylic server version %s (protocol %d)", P.VERSION, P.PROTOCOL)
    log.info("Loading properties")
    props = load_props(args.properties)

    def num(v, default):
        try:
            return int(v)
        except (TypeError, ValueError):
            return default

    cfg = dict(
        name=(args.name or props["server-name"])[:32],
        motd=(args.motd or props["motd"])[:64],
        port=args.port or num(props["server-port"], P.DEFAULT_PORT),
        max_players=max(1, min(P.MAX_PLAYERS_LIMIT, args.max_players or num(props["max-players"], 8))),
        level=args.world or props["level-name"] or "world",
        seed=args.seed if args.seed is not None else (num(props["level-seed"], None) if props["level-seed"] else None),
        lan=not args.no_lan and props["lan-broadcast"].lower() != "false",
    )
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    srv = Server(cfg, loop)
    code = 0
    try:
        code = loop.run_until_complete(srv.run()) or 0
    except KeyboardInterrupt:
        pass
    finally:
        if code == 0:
            try:
                loop.run_until_complete(srv.shutdown())
            except KeyboardInterrupt:
                pass
        loop.close()
    sys.exit(code)


if __name__ == "__main__":
    main()
