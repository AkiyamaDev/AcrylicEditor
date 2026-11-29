import json
import os
import sys

CS = 16                 # размер чанка по X и Z
H = 192                # увеличенная вертикальная глубина мира
SEA_LEVEL = 48
SEED = 1337
DAY_LENGTH = 240.0      # секунд на сутки
EYE = 1.62
PLAYER_W = 0.3          # половина ширины
PLAYER_H = 1.8
REACH = 6.0

if getattr(sys, "frozen", False):                  # запуск из exe (PyInstaller)
    ROOT = os.path.dirname(sys.executable)         # рядом с exe: settings.json, logs/
    RES = getattr(sys, "_MEIPASS", ROOT)           # вшитые ресурсы
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    RES = ROOT


def asset_dirs(*parts):
    """Папки ресурса в порядке приоритета: рядом с exe (ROOT — правки пользователя) → вшитые в exe (RES).
    Без этого exe искал textures/blocks, textures/ui и layouts только рядом с собой, а в сборку они
    попадали во временную папку _MEIPASS и игнорировались: в билде оставались «старые» текстуры."""
    seen, out = set(), []
    for base in (ROOT, RES):
        d = os.path.normpath(os.path.join(base, *parts))
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def find_asset(*parts):
    """Путь к существующему файлу ресурса (сначала ROOT, затем RES) либо к варианту в ROOT, если его нет нигде."""
    for d in asset_dirs(*parts):
        if os.path.exists(d):
            return d
    return os.path.join(ROOT, *parts)


SETTINGS_PATH = os.path.join(ROOT, "settings.json")
LOG_PATH = os.path.join(ROOT, "logs", "latest.log")

DEFAULTS = {"render_distance": 5, "sensitivity": 0.12, "fov": 75, "particles": True, "volume": 0.7, "window_width": 1280, "window_height": 720, "fullscreen": False,
            "nick": "Player", "last_ip": "127.0.0.1", "last_port": "25565", "skin_path": "", "view_bob": True}


def load_settings() -> dict:
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            s.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    try:
        s["volume"] = max(0., min(1., float(s["volume"])))
    except (TypeError, ValueError, OverflowError):
        s["volume"] = DEFAULTS["volume"]
    return s


def save_settings(s: dict):
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2)
    except OSError:
        pass
