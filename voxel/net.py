"""Сетевая часть клиента: TCP-соединение с сервером (в фоновых потоках) и поиск серверов в LAN (UDP-маяки).
Главный поток игры ничего не блокирует: входящие сообщения забираются из очереди NetClient.q."""
import logging
import queue
import socket
import sys
import threading
import time

from . import protocol as P

LOG = logging.getLogger("pyvoxel")


def _reason(e: Exception) -> str:
    if isinstance(e, ConnectionRefusedError):
        return "Сервер не принимает подключения (проверьте IP, порт и что сервер запущен)"
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "Время ожидания истекло"
    if isinstance(e, socket.gaierror):
        return "Не удалось найти адрес сервера"
    if isinstance(e, ConnectionResetError):
        return "Соединение сброшено"
    return f"{type(e).__name__}: {e}"


class NetClient:
    """Сообщения от сервера → self.q (dict). Служебные: {'t': '_fail'|'_closed', 'reason': str}."""

    def __init__(self):
        self.q = queue.Queue()
        self.outq = queue.Queue()
        self.sock = None
        self.alive = False
        self._reported = False
        self.addr = ""

    def connect(self, host: str, port: int, nick: str, skin_data: str = "", skin_legacy: bool = False):
        self.alive = True
        self.addr = f"{host}:{port}"
        threading.Thread(target=self._run, args=(host, port, nick, skin_data, skin_legacy),
                         daemon=True, name="net-reader").start()

    def _report(self, t, reason):
        if not self._reported:
            self._reported = True
            self.q.put({"t": t, "reason": reason})

    def _run(self, host, port, nick, skin_data="", skin_legacy=False):
        try:
            s = socket.create_connection((host, port), timeout=6.0)
        except OSError as e:
            self.alive = False
            self._report("_fail", _reason(e))
            return
        try:
            s.settimeout(None)
            try:
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            self.sock = s
            threading.Thread(target=self._writer, args=(s,), daemon=True, name="net-writer").start()
            safe_skin = skin_data if isinstance(skin_data, str) and len(skin_data) <= P.MAX_SKIN_B64 else ""
            self.send({"t": "hello", "nick": nick, "proto": P.PROTOCOL, "ver": P.VERSION,
                       "skin": safe_skin, "skin_legacy": bool(skin_legacy)})
            buf = b""
            while self.alive:
                data = s.recv(65536)
                if not data:
                    raise ConnectionError("Сервер закрыл соединение")
                buf += data
                while True:
                    i = buf.find(b"\n")
                    if i < 0:
                        break
                    line, buf = buf[:i], buf[i + 1:]
                    if line:
                        self.q.put(P.decode(line))
                if len(buf) > P.MAX_LINE:
                    raise ValueError("слишком длинное сообщение")
        except (OSError, ValueError) as e:
            if self.alive:
                self._report("_closed", _reason(e))
        finally:
            self.alive = False
            self.outq.put(None)
            try:
                s.close()
            except OSError:
                pass

    def _writer(self, s):
        while True:
            data = self.outq.get()
            if data is None:
                return
            try:
                s.sendall(data)
            except OSError as e:
                if self.alive:
                    self._report("_closed", _reason(e))
                return

    def send(self, msg: dict):
        if self.alive:
            self.outq.put(P.encode(msg))

    def close(self):
        self.alive = False
        self._reported = True
        self.outq.put(None)
        s = self.sock
        if s is not None:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                s.close()
            except OSError:
                pass


class LanScanner:
    """Слушает UDP-маяки серверов. servers: sid -> dict(ip, port, name, motd, players, max, proto, seen)."""
    TTL = 6.0

    def __init__(self):
        self.sock = None
        self.servers = {}
        self.error = ""

    @property
    def active(self):
        return self.sock is not None

    def start(self):
        if self.sock is not None:
            return
        self.servers.clear()
        self.error = ""
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT") and sys.platform != "win32":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            s.bind(("", P.BEACON_PORT))
            s.setblocking(False)
        except OSError as e:
            s.close()
            self.error = f"поиск в сети недоступен: {e}"
            LOG.warning("LAN-поиск: %s", self.error)
            return
        self.sock = s

    def stop(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    def refresh(self):
        self.servers.clear()

    def poll(self):
        s = self.sock
        now = time.time()
        if s is not None:
            for _ in range(64):
                try:
                    data, addr = s.recvfrom(4096)
                except (BlockingIOError, InterruptedError):
                    break
                except OSError:
                    continue
                info = P.parse_beacon(data)
                if info is None:
                    continue
                try:
                    sid, ip = str(info["sid"]), addr[0]
                    old = self.servers.get(sid)
                    if old is not None and not (old["ip"].startswith("127.") and not ip.startswith("127.")):
                        ip = old["ip"]
                    self.servers[sid] = dict(
                        sid=sid, ip=ip, port=int(info["port"]), name=str(info.get("name", "Server"))[:32],
                        motd=str(info.get("motd", ""))[:64], players=int(info.get("players", 0)),
                        max=int(info.get("max", 0)), proto=int(info.get("proto", 0)), seen=now)
                except (TypeError, ValueError):
                    continue
        for sid in [k for k, v in self.servers.items() if now - v["seen"] > self.TTL]:
            del self.servers[sid]

    def list(self):
        return sorted(self.servers.values(), key=lambda v: (v["name"].lower(), v["ip"], v["port"]))
