"""Параметры 3D-моделей (layouts/models.json). Правятся во вкладке «Модели» редактора, игра подхватывает
изменения на лету (раз в ~0.5 с). Модуль не зависит от pyglet/moderngl.

Модель игрока — список частей (кубоидов) в «блоковых» единицах до общего масштаба `scale`:
  kind  limb — конечность: качается вокруг pivot (сустава) на угол swing*коэффициент, центр = pivot + R·(0,-half_y,0)
        body — торс: при приседании сжимается по высоте (squash)
        head — голова: наклоняется по pitch, при приседании опускается
        item — предмет в руке (рисуется только если в руке блок)
  uv / uv_left_legacy — имена областей скина (см. UV_NAMES в remote.py); overlay_* — внешний слой скина."""
import copy
import json
import os
import time

from .config import ROOT

PATH = os.path.join(ROOT, "layouts", "models.json")


def _path():
    from .config import find_asset
    return find_asset("layouts", "models.json")

DEFAULT_PLAYER = {
    "scale": 0.9,
    "crouch_drop": 0.10,
    "parts": [
        {"id": "leg_r", "kind": "limb", "pivot": [-0.1125, 0.75, 0.0], "half": [0.1125, 0.375, 0.1125], "swing": 0.45,
         "uv": "RLEG", "overlay_uv": "RLEG_O", "overlay_half": [0.116, 0.379, 0.116], "enabled": True},
        {"id": "leg_l", "kind": "limb", "pivot": [0.1125, 0.75, 0.0], "half": [0.1125, 0.375, 0.1125], "swing": -0.45,
         "uv": "LLEG", "uv_legacy": "RLEG", "overlay_uv": "LLEG_O", "overlay_half": [0.116, 0.379, 0.116], "enabled": True},
        {"id": "body", "kind": "body", "center": [0.0, 1.0125, 0.0], "half": [0.225, 0.3375, 0.1125], "squash": 0.12,
         "uv": "BODY", "overlay_uv": "BODY_O", "overlay_half": [0.229, 0.3415, 0.116], "enabled": True},
        {"id": "arm_r", "kind": "limb", "pivot": [-0.3375, 1.35, 0.0], "half": [0.1125, 0.3375, 0.1125], "swing": -0.55,
         "uv": "RARM", "overlay_uv": "RARM_O", "overlay_half": [0.116, 0.341, 0.116], "enabled": True},
        {"id": "arm_l", "kind": "limb", "pivot": [0.3375, 1.35, 0.0], "half": [0.1125, 0.3375, 0.1125], "swing": 0.55,
         "uv": "LARM", "uv_legacy": "RARM", "overlay_uv": "LARM_O", "overlay_half": [0.116, 0.341, 0.116], "enabled": True},
        {"id": "head", "kind": "head", "center": [0.0, 1.575, 0.0], "half": [0.225, 0.225, 0.225],
         "uv": "HEAD", "overlay_uv": "HEAD_O", "overlay_half": [0.229, 0.229, 0.229], "enabled": True},
        {"id": "held_item", "kind": "item", "center": [0.43, 0.78, -0.02], "half": [0.105, 0.105, 0.105], "swing": 0.35,
         "uv": "RARM", "enabled": True},
    ],
}

DEFAULT_HAND = {"half": [0.125, 0.375, 0.125], "overlay_half": [0.132, 0.382, 0.132],
                "pos": [0.0, 0.0, 0.0], "rot": [0.0, 0.0, 0.0], "scale": 1.0, "visible": True}

DEFAULT = {"version": 1, "player": DEFAULT_PLAYER, "hand": DEFAULT_HAND}

_cache = {"data": None, "mt": None, "next": 0.0}


def default_models():
    return copy.deepcopy(DEFAULT)


def _vec3(v, fallback):
    try:
        a = [float(x) for x in v]
        if len(a) == 3 and all(abs(x) < 50 for x in a):
            return a
    except (TypeError, ValueError):
        pass
    return list(fallback)


def _angles(v):
    try:
        a = [float(x) for x in v]
        if len(a) == 3:
            return [max(-360.0, min(360.0, x)) for x in a]
    except (TypeError, ValueError):
        pass
    return [0.0, 0.0, 0.0]


def _clean_hand(src):
    """Рука от первого лица: размеры, смещение (pos), поворот в градусах (rot), масштаб и видимость."""
    src = src if isinstance(src, dict) else {}
    out = {"half": _vec3(src.get("half"), DEFAULT_HAND["half"]),
           "overlay_half": _vec3(src.get("overlay_half"), DEFAULT_HAND["overlay_half"]),
           "pos": _vec3(src.get("pos"), DEFAULT_HAND["pos"]),
           "rot": _angles(src.get("rot")),
           "scale": 1.0, "visible": bool(src.get("visible", True))}
    out["half"] = [max(0.002, abs(x)) for x in out["half"]]
    out["overlay_half"] = [max(0.002, abs(x)) for x in out["overlay_half"]]
    out["pos"] = [max(-3.0, min(3.0, x)) for x in out["pos"]]
    try:
        out["scale"] = max(0.05, min(5.0, float(src.get("scale", 1.0))))
    except (TypeError, ValueError):
        pass
    return out


def _clean_player(src):
    """Приводит данные из файла к безопасному виду: плохие значения заменяются стандартными."""
    base = {p["id"]: p for p in DEFAULT_PLAYER["parts"]}
    out = {"scale": 0.9, "crouch_drop": 0.10, "parts": []}
    try:
        out["scale"] = max(0.05, min(5.0, float(src.get("scale", 0.9))))
        out["crouch_drop"] = max(-1.0, min(1.0, float(src.get("crouch_drop", 0.10))))
    except (TypeError, ValueError, AttributeError):
        pass
    parts = src.get("parts") if isinstance(src, dict) else None
    if not isinstance(parts, list):
        parts = DEFAULT_PLAYER["parts"]
    for p in parts:
        if not isinstance(p, dict) or p.get("kind") not in ("limb", "body", "head", "item"):
            continue
        d = copy.deepcopy(base.get(p.get("id"), {}))
        d.update({k: v for k, v in p.items() if k in ("id", "kind", "uv", "uv_legacy", "overlay_uv", "enabled")})
        fb = base.get(p.get("id"), {})
        for k in ("pivot", "center", "half", "overlay_half"):
            if k in p or k in fb:
                d[k] = _vec3(p.get(k, fb.get(k)), fb.get(k, [0.0, 0.0, 0.0]))
        for k in ("swing", "squash"):
            if k in p or k in fb:
                try:
                    d[k] = float(p.get(k, fb.get(k, 0.0)))
                except (TypeError, ValueError):
                    d[k] = float(fb.get(k, 0.0))
        d["half"] = [max(0.002, abs(x)) for x in d.get("half", [0.1, 0.1, 0.1])]
        if "overlay_half" in d:
            d["overlay_half"] = [max(0.002, abs(x)) for x in d["overlay_half"]]
        d.setdefault("enabled", True)
        out["parts"].append(d)
    return out


def load():
    """Данные моделей с горячей перезагрузкой (проверка файла не чаще раза в 0.5 с)."""
    now = time.perf_counter()
    if _cache["data"] is not None and now < _cache["next"]:
        return _cache["data"]
    _cache["next"] = now + 0.5
    try:
        mt = os.stat(_path()).st_mtime_ns
    except OSError:
        mt = None
    if _cache["data"] is not None and mt == _cache["mt"]:
        return _cache["data"]
    raw = {}
    if mt is not None:
        try:
            with open(_path(), "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, ValueError):
            if _cache["data"] is not None:
                return _cache["data"]          # файл как раз пишется — оставляем прошлую версию
            raw = {}
    _cache["mt"] = mt
    _cache["data"] = {
        "player": _clean_player(raw.get("player") or {}),
        "hand": _clean_hand(raw.get("hand")),
    }
    return _cache["data"]


def player():
    return load()["player"]


def hand():
    return load()["hand"]
