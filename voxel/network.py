"""Простой TCP-клиент Acrylic и UDP LAN discovery (JSON newline packets)."""
from __future__ import annotations
import json
import queue
import socket
import threading
import time

DISCOVERY_PORT = 25566


def _encode(packet):
    return (json.dumps(packet, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def discover_lan(timeout=0.75):
    """Ищет Acrylic-серверы в локальной сети через UDP broadcast."""
    found = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.settimeout(0.12)
        sock.bind(("", 0))
        request = json.dumps({"type": "ac_discover"}).encode("utf-8")
        for target in ("255.255.255.255", "127.0.0.1"):
            try:
                sock.sendto(request, (target, DISCOVERY_PORT))
            except OSError:
                pass
        deadline = time.monotonic() + max(0.1, timeout)
        while time.monotonic() < deadline:
            try:
                raw, addr = sock.recvfrom(4096)
                packet = json.loads(raw.decode("utf-8"))
                if packet.get("type") != "ac_server":
                    continue
                host = str(packet.get("host") or addr[0])
                port = int(packet.get("port", 25565))
                key = (host, port)
                found[key] = {
                    "name": str(packet.get("name", "Acrylic Server")),
                    "host": host, "port": port,
                    "players": int(packet.get("players", 0)),
                    "max_players": int(packet.get("max_players", 16)),
                    "motd": str(packet.get("motd", "")),
                    "world": str(packet.get("world", "Acrylic World")),
                }
            except socket.timeout:
                continue
            except (ValueError, OSError, UnicodeError):
                continue
    finally:
        sock.close()
    # Broadcast и loopback могут обнаружить один сервер двумя адресами.
    # Для одного имени/порта оставляем сетевой адрес, loopback — только если он единственный.
    result = list(found.values())
    preferred = {}
    for item in result:
        key = (item["name"], item["port"])
        old = preferred.get(key)
        loopback = item["host"].startswith("127.")
        old_loopback = old and old["host"].startswith("127.")
        if old is None or (old_loopback and not loopback):
            preferred[key] = item
    return list(preferred.values())


class LanClient:
    def __init__(self, sock, nickname, login):
        self.socket = sock
        self.nickname = nickname
        self.login = login
        self.incoming = queue.Queue()
        self.send_lock = threading.Lock()
        self.running = True
        self.thread = threading.Thread(target=self._reader, name="Acrylic-NetReader", daemon=True)
        self.thread.start()

    @classmethod
    def connect(cls, host, port, nickname, timeout=4.0):
        nickname = str(nickname).strip()
        if not 2 <= len(nickname) <= 16 or not all(c.isalnum() or c == "_" for c in nickname):
            raise ValueError("Ник должен быть 2–16 символов: буквы, цифры или _")
        sock = socket.create_connection((host, int(port)), timeout=timeout)
        try:
            sock.settimeout(timeout)
            sock.sendall(_encode({"type": "login", "nickname": nickname}))
            file = sock.makefile("r", encoding="utf-8")
            raw = file.readline()
            if not raw:
                raise ConnectionError("Сервер закрыл соединение при входе")
            packet = json.loads(raw)
            if packet.get("type") == "disconnect":
                raise ConnectionError(str(packet.get("reason", "Вход отклонён")))
            if packet.get("type") != "login_success":
                raise ConnectionError("Некорректный ответ сервера")
            sock.settimeout(None)
            # Reader uses same buffered stream to preserve any bytes already buffered by readline.
            return cls(sock, nickname, (packet, file))
        except Exception:
            sock.close()
            raise

    def _reader(self):
        login, file = self.login
        self.incoming.put(login)
        try:
            for raw in file:
                if not self.running:
                    break
                try:
                    self.incoming.put(json.loads(raw))
                except (ValueError, UnicodeError):
                    continue
        except (OSError, ConnectionError):
            pass
        finally:
            self.running = False
            self.incoming.put({"type": "connection_lost"})

    def send(self, packet):
        if not self.running:
            return False
        try:
            with self.send_lock:
                self.socket.sendall(_encode(packet))
            return True
        except OSError:
            self.running = False
            return False

    def poll(self, limit=200):
        packets = []
        for _ in range(limit):
            try:
                packets.append(self.incoming.get_nowait())
            except queue.Empty:
                break
        return packets

    def close(self):
        self.running = False
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.socket.close()
        except OSError:
            pass
