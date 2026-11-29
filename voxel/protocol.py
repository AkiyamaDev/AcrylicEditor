"""Общий протокол Acrylic: константы, кодирование сообщений, формат LAN-маяка.
Только стандартная библиотека — модуль используется и клиентом, и server.py.

Транспорт: TCP, сообщения — JSON, по одному на строку (разделитель \\n).
Обнаружение серверов: сервер раз в ~1.5 с шлёт UDP-широковещательный «маяк» на BEACON_PORT."""
import base64
import json
import re
import socket

VERSION = "0.4"
# Clients synthesize terrain locally: mixing registries would silently diverge.
PROTOCOL = 3
DEFAULT_PORT = 25565
BEACON_PORT = 25570
BEACON_MAGIC = b"ACRYLIC1|"
MAX_LINE = 1 << 20
# 64x64 PNG skins fit in 16 KiB; base64 expands to at most 21,848 chars.
MAX_SKIN_BYTES = 16_384
MAX_SKIN_B64 = 22_000
MAX_PLAYERS_LIMIT = 32
NICK_RE = re.compile(r"^\w{2,16}$")        # буквы (в т.ч. кириллица), цифры, _


def sanitize_skin_png(value) -> str:
    """Return a bounded standard Minecraft PNG skin payload, or an empty string.

    Dimensions are checked from the PNG IHDR before clients hand bytes to Pillow.
    This prevents tiny compressed payloads from expanding into arbitrarily large images.
    """
    if not isinstance(value, str) or not value or len(value) > MAX_SKIN_B64:
        return ""
    try:
        raw = base64.b64decode(value.encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError):
        return ""
    if (len(raw) > MAX_SKIN_BYTES or len(raw) < 24 or
            raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR"):
        return ""
    width = int.from_bytes(raw[16:20], "big")
    height = int.from_bytes(raw[20:24], "big")
    return value if (width, height) in ((64, 64), (64, 32)) else ""


def valid_nick(nick) -> bool:
    return isinstance(nick, str) and bool(NICK_RE.match(nick))


def encode(msg: dict) -> bytes:
    return json.dumps(msg, separators=(",", ":"), ensure_ascii=False).encode("utf-8") + b"\n"


def decode(line: bytes) -> dict:
    obj = json.loads(line.decode("utf-8"))
    if not isinstance(obj, dict) or not isinstance(obj.get("t"), str):
        raise ValueError("bad message")
    return obj


def make_beacon(info: dict) -> bytes:
    return BEACON_MAGIC + json.dumps(info, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def parse_beacon(data: bytes):
    if not data.startswith(BEACON_MAGIC):
        return None
    try:
        info = json.loads(data[len(BEACON_MAGIC):].decode("utf-8"))
    except ValueError:
        return None
    if not isinstance(info, dict) or not isinstance(info.get("port"), int) or "sid" not in info:
        return None
    return info


def local_ips() -> list:
    """Адреса этого компьютера в локальных сетях (без 127.x)."""
    ips = set()
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))             # пакеты не отправляются, нужен только выбор интерфейса
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(ip for ip in ips if ip and not ip.startswith("127.") and ip != "0.0.0.0")


def broadcast_targets(ips=None) -> list:
    """Куда слать маяк: общий широковещательный, loopback (клиент на этой же машине) и x.y.z.255 по каждому интерфейсу."""
    out = ["255.255.255.255", "127.0.0.1"]
    for ip in (local_ips() if ips is None else ips):
        parts = ip.split(".")
        if len(parts) == 4:
            out.append(".".join(parts[:3] + ["255"]))
    return list(dict.fromkeys(out))
