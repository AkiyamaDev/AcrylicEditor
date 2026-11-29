
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Acrylic Dedicated Server
LAN Multiplayer Server

Запуск:
    python server.py

Подключение:
    IP: 0.0.0.0 (для всех сетевых интерфейсов)
    Port: 25565

Зависимости:
    Только стандартная библиотека Python.
"""

import socket
import threading
import json
import time
import logging
import os
import sys
import uuid
import queue
from datetime import datetime


# ============================================================
# CONFIGURATION
# ============================================================

SERVER_NAME = "Acrylic Server"
SERVER_VERSION = "1.0.0"

HOST = "0.0.0.0"
PORT = 25565

MAX_PLAYERS = 16

DISCOVERY_PORT = 25566
DISCOVERY_INTERVAL = 1.0

MOTD = "Welcome to Acrylic!"
WORLD_NAME = "Acrylic World"

LOG_DIR = "logs"
LOG_FILE = os.path.join(LOG_DIR, "server.log")

BUFFER_SIZE = 65536


# ============================================================
# COLORS
# ============================================================

class Colors:
    RESET = "\033[0m"
    GRAY = "\033[90m"
    WHITE = "\033[97m"
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    CYAN = "\033[96m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"


# ============================================================
# LOGGING
# ============================================================

os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)

log = logging.getLogger("Acrylic")


def info(message):
    log.info(message)


def warning(message):
    log.warning(message)


def error(message):
    log.error(message)


# ============================================================
# SERVER
# ============================================================

class AcrylicServer:

    def __init__(self):

        self.running = False

        self.server_socket = None
        self.discovery_socket = None

        self.players = {}
        self.players_lock = threading.RLock()

        self.world_lock = threading.RLock()

        self.start_time = time.time()

        self.server_id = str(uuid.uuid4())

        self.world_state = {
            "name": WORLD_NAME,
            "time": 0.25,
            "time_running": True,
            "blocks": {}
        }

        self.commands = {
            "help": self.cmd_help,
            "list": self.cmd_list,
            "stop": self.cmd_stop,
            "say": self.cmd_say,
            "broadcast": self.cmd_say,
            "uptime": self.cmd_status,
            "who": self.cmd_list,
            "kick": self.cmd_kick,
            "time": self.cmd_time,
            "tps": self.cmd_tps,
            "status": self.cmd_status,
        }

        self.packet_queue = queue.Queue()

    # ========================================================
    # START
    # ========================================================

    def start(self):

        self.running = True

        self.print_banner()

        try:

            self.server_socket = socket.socket(
                socket.AF_INET,
                socket.SOCK_STREAM
            )

            self.server_socket.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_REUSEADDR,
                1
            )

            self.server_socket.bind((HOST, PORT))
            self.server_socket.listen(MAX_PLAYERS)

            self.server_socket.settimeout(1.0)

        except OSError as exc:

            error(f"Не удалось запустить сервер: {exc}")
            self.running = False
            return

        info(f"Starting Acrylic server version {SERVER_VERSION}")
        info(f"Listening on {HOST}:{PORT}")
        info(f"Maximum players: {MAX_PLAYERS}")
        info(f"World: {WORLD_NAME}")
        info("Preparing spawn area...")

        threading.Thread(
            target=self.accept_loop,
            daemon=True
        ).start()

        threading.Thread(
            target=self.discovery_loop,
            daemon=True
        ).start()

        threading.Thread(
            target=self.world_loop,
            daemon=True
        ).start()

        info("Done! Server is ready.")
        info("Type help for available commands.")

        self.console_loop()

    # ========================================================
    # BANNER
    # ========================================================

    def print_banner(self):

        print(Colors.CYAN + r"""
     _                    _ _
    / \   ___ _ __ _   _| (_) ___
   / _ \ / __| '__| | | | | |/ __|
  / ___ \\__ \ |  | |_| | | | (__
 /_/   \_\___/_|   \__,_|_|_|\___|

""" + Colors.RESET)

        print(Colors.GRAY + "       Dedicated Multiplayer Server")
        print("       Version " + SERVER_VERSION)
        print(Colors.RESET)

    # ========================================================
    # CONNECTIONS
    # ========================================================

    def accept_loop(self):

        while self.running:

            try:

                client, address = self.server_socket.accept()

                with self.players_lock:
                    count = len(self.players)

                if count >= MAX_PLAYERS:

                    self.send_packet(client, {
                        "type": "disconnect",
                        "reason": "Server is full"
                    })

                    client.close()
                    continue

                threading.Thread(
                    target=self.client_handler,
                    args=(client, address),
                    daemon=True
                ).start()

            except socket.timeout:
                continue

            except OSError:

                if self.running:
                    error("Ошибка TCP-сервера")

                break

    # ========================================================
    # CLIENT HANDLER
    # ========================================================

    def client_handler(self, client, address):

        player_id = str(uuid.uuid4())

        player = {
            "id": player_id,
            "nickname": None,
            "socket": client,
            "address": address,
            "joined": time.time(),
            "position": [8.0, 30.0, 8.0],
            "rotation": [0.0, 0.0],
            "health": 20
        }

        try:

            client.settimeout(30)

            file = client.makefile("r", encoding="utf-8")

            # Первый пакет должен содержать login.

            raw = file.readline()

            if not raw:
                return

            packet = json.loads(raw)

            if packet.get("type") != "login":
                raise ValueError("Expected login packet")

            nickname = str(packet.get("nickname", "")).strip()

            if not self.valid_nickname(nickname):
                self.send_packet(client, {
                    "type": "disconnect",
                    "reason": "Invalid nickname"
                })
                return

            with self.players_lock:

                if any(
                    p["nickname"].lower() == nickname.lower()
                    for p in self.players.values()
                    if p["nickname"]
                ):

                    self.send_packet(client, {
                        "type": "disconnect",
                        "reason": "Nickname already in use"
                    })

                    return

                player["nickname"] = nickname
                self.players[player_id] = player

            client.settimeout(None)

            info(
                f"{nickname}[/"
                f"{address[0]}:{address[1]}] "
                f"logged in with entity ID {player_id[:8]}"
            )

            self.send_packet(client, {
                "type": "login_success",
                "player_id": player_id,
                "server": SERVER_NAME,
                "version": SERVER_VERSION,
                "motd": MOTD,
                "world": self.world_state,
                "players": self.get_player_list()
            })

            self.broadcast({
                "type": "player_join",
                "player": self.public_player(player)
            }, exclude=player_id)

            self.broadcast_chat(
                f"{nickname} joined the game."
            )

            for raw in file:

                if not self.running:
                    break

                try:

                    packet = json.loads(raw)

                    self.handle_packet(player, packet)

                except json.JSONDecodeError:

                    warning(
                        f"Invalid JSON from {nickname}"
                    )

                except Exception as exc:

                    warning(
                        f"Packet error from {nickname}: {exc}"
                    )

        except (ConnectionError, OSError, ValueError):

            pass

        except Exception as exc:

            error(f"Client error: {exc}")

        finally:

            with self.players_lock:
                existed = self.players.pop(player_id, None)

            try:
                client.close()
            except OSError:
                pass

            if existed:

                nickname = player["nickname"]

                info(f"{nickname} lost connection")

                self.broadcast({
                    "type": "player_leave",
                    "player_id": player_id
                })

                self.broadcast_chat(
                    f"{nickname} left the game."
                )

    # ========================================================
    # PACKETS
    # ========================================================

    def handle_packet(self, player, packet):

        ptype = packet.get("type")

        if ptype == "chat":

            message = str(packet.get("message", ""))[:256]

            if message.strip():

                self.broadcast_chat(
                    f"<{player['nickname']}> {message}"
                )

        elif ptype == "player_update":

            position = packet.get("position")
            rotation = packet.get("rotation")

            if not self.valid_vector(position, 3):
                return

            if not self.valid_vector(rotation, 2):
                return

            player["position"] = [
                float(v) for v in position
            ]

            player["rotation"] = [
                float(v) for v in rotation
            ]

            self.broadcast({
                "type": "player_update",
                "player_id": player["id"],
                "position": player["position"],
                "rotation": player["rotation"]
            }, exclude=player["id"])

        elif ptype == "block_update":

            pos = packet.get("position")
            block = packet.get("block")

            if not self.valid_vector(pos, 3):
                return

            if not isinstance(block, int) or not 0 <= block <= 255:
                return

            x, y, z = [int(v) for v in pos]

            if not (-100000 <= x <= 100000 and
                    0 <= y <= 255 and
                    -100000 <= z <= 100000):
                return

            key = f"{x},{y},{z}"

            with self.world_lock:

                if block == 0:
                    self.world_state["blocks"].pop(key, None)
                else:
                    self.world_state["blocks"][key] = block

            self.broadcast({
                "type": "block_update",
                "position": [x, y, z],
                "block": block
            })

        elif ptype == "ping":

            self.send_packet(player["socket"], {
                "type": "pong",
                "time": time.time()
            })

    # ========================================================
    # VALIDATION
    # ========================================================

    @staticmethod
    def valid_nickname(nickname):

        if not 2 <= len(nickname) <= 16:
            return False

        return all(
            c.isalnum() or c == "_"
            for c in nickname
        )

    @staticmethod
    def valid_vector(value, length):

        if not isinstance(value, (list, tuple)):
            return False

        if len(value) != length:
            return False

        try:

            return all(
                isinstance(v, (int, float))
                and abs(v) < 1000000
                for v in value
            )

        except (TypeError, ValueError):
            return False

    # ========================================================
    # SEND / BROADCAST
    # ========================================================

    @staticmethod
    def send_packet(client, packet):

        try:

            data = (
                json.dumps(packet, ensure_ascii=False)
                + "\n"
            ).encode("utf-8")

            client.sendall(data)

        except (OSError, TypeError, ValueError):
            pass

    def broadcast(self, packet, exclude=None):

        with self.players_lock:

            players = list(self.players.values())

        for player in players:

            if player["id"] == exclude:
                continue

            self.send_packet(
                player["socket"],
                packet
            )

    def broadcast_chat(self, message):

        info(f"[CHAT] {message}")

        self.broadcast({
            "type": "chat",
            "message": message
        })

    # ========================================================
    # PLAYER INFO
    # ========================================================

    def public_player(self, player):

        return {
            "id": player["id"],
            "nickname": player["nickname"],
            "position": player["position"],
            "rotation": player["rotation"],
            "health": player["health"]
        }

    def get_player_list(self):

        with self.players_lock:

            return [
                self.public_player(p)
                for p in self.players.values()
            ]

    # ========================================================
    # LAN DISCOVERY
    # ========================================================

    def discovery_loop(self):

        try:

            sock = socket.socket(
                socket.AF_INET,
                socket.SOCK_DGRAM
            )

            sock.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_REUSEADDR,
                1
            )

            sock.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_BROADCAST,
                1
            )

            sock.bind(("", DISCOVERY_PORT))
            sock.settimeout(1.0)

            self.discovery_socket = sock

        except OSError as exc:

            warning(f"LAN discovery unavailable: {exc}")
            return

        while self.running:

            try:

                data, address = sock.recvfrom(4096)

                packet = json.loads(
                    data.decode("utf-8")
                )

                if packet.get("type") != "ac_discover":
                    continue

                response = {
                    "type": "ac_server",
                    "name": SERVER_NAME,
                    "version": SERVER_VERSION,
                    "motd": MOTD,
                    "host": address[0],
                    "port": PORT,
                    "players": len(self.players),
                    "max_players": MAX_PLAYERS,
                    "world": WORLD_NAME
                }

                sock.sendto(
                    json.dumps(response).encode("utf-8"),
                    address
                )

            except socket.timeout:
                continue

            except Exception:
                continue

        sock.close()

    # ========================================================
    # WORLD TICK
    # ========================================================

    def world_loop(self):

        last = time.time()

        while self.running:

            now = time.time()
            dt = min(now - last, 0.1)
            last = now

            with self.world_lock:

                if self.world_state["time_running"]:

                    self.world_state["time"] = (
                        self.world_state["time"] + dt / 240.0
                    ) % 1.0

            time.sleep(0.05)

    # ========================================================
    # CONSOLE
    # ========================================================

    def console_loop(self):

        while self.running:

            try:

                command = input(
                    Colors.CYAN + "Acrylic> "
                    + Colors.RESET
                ).strip()

                if not command:
                    continue

                parts = command.split()
                name = parts[0].lower()
                args = parts[1:]

                handler = self.commands.get(name)

                if handler:
                    try:
                        handler(args)
                    except Exception as exc:
                        error(f"Command error: {exc}")
                else:
                    warning("Unknown command. Type help.")

            except (KeyboardInterrupt, EOFError):

                self.stop()
                break

    # ========================================================
    # COMMANDS
    # ========================================================

    def cmd_help(self, args):

        info("Available commands:")

        for command in self.commands:
            info(f"  {command}")

    def cmd_list(self, args):

        players = self.get_player_list()

        info(
            f"Players ({len(players)}/{MAX_PLAYERS}):"
        )

        for player in players:
            info(f" - {player['nickname']}")

    def cmd_say(self, args):

        if args:
            self.broadcast_chat(
                "[Server] " + " ".join(args)
            )

    def cmd_kick(self, args):

        if not args:
            warning("Usage: kick <nickname>")
            return

        nickname = args[0].lower()

        with self.players_lock:

            target = next(
                (
                    p for p in self.players.values()
                    if p["nickname"].lower() == nickname
                ),
                None
            )

        if target:

            self.send_packet(target["socket"], {
                "type": "disconnect",
                "reason": "Kicked by server"
            })

            try:
                target["socket"].shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

            info(f"Kicked {target['nickname']}")

        else:
            warning("Player not found")

    def cmd_time(self, args):

        if not args:
            info(
                f"World time: {self.world_state['time']:.3f}"
            )
            return

        value = args[0].lower()

        presets = {
            "day": 0.25,
            "night": 0.75,
            "sunrise": 0.0,
            "sunset": 0.5
        }

        if value == "stop":
            self.world_state["time_running"] = False

        elif value == "run":
            self.world_state["time_running"] = True

        elif value in presets:
            self.world_state["time"] = presets[value]

        else:
            warning("Usage: time day|night|sunrise|sunset|stop|run")
            return

        info("World time updated")

    def cmd_tps(self, args):

        info("Server tick rate: 20 TPS")

    def cmd_status(self, args):

        uptime = int(time.time() - self.start_time)

        info(f"Server: {SERVER_NAME}")
        info(f"Version: {SERVER_VERSION}")
        info(f"Uptime: {uptime}s")
        info(f"Players: {len(self.players)}/{MAX_PLAYERS}")
        info(f"World: {WORLD_NAME}")

    def cmd_stop(self, args):

        self.stop()

    # ========================================================
    # STOP
    # ========================================================

    def stop(self):

        if not self.running:
            return

        info("Stopping Acrylic server...")

        self.running = False

        with self.players_lock:

            players = list(self.players.values())

        for player in players:

            self.send_packet(player["socket"], {
                "type": "disconnect",
                "reason": "Server shutting down"
            })

            try:
                player["socket"].shutdown(socket.SHUT_RDWR)
                player["socket"].close()
            except OSError:
                pass

        if self.server_socket:

            try:
                self.server_socket.close()
            except OSError:
                pass

        if self.discovery_socket:

            try:
                self.discovery_socket.close()
            except OSError:
                pass

        info("Server stopped.")
        logging.shutdown()


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":

    server = AcrylicServer()

    try:
        server.start()

    except KeyboardInterrupt:
        server.stop()
