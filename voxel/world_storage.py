"""Локальные сохранения одиночных миров Acrylic."""
from __future__ import annotations

import gzip
import json
import os
import re
import uuid
from datetime import datetime

import numpy as np

from .config import ROOT, H
from .blocks import NAMES
from .world import World, GENERATOR, PREV_GENERATOR, LEGACY_GENERATOR, FLAT_GENERATOR, PLAINS_GENERATOR, ALL_GENERATORS

WORLDS_DIR = os.path.join(ROOT, "worlds")
WORLD_TYPES = {
    "beautiful": (PLAINS_GENERATOR, "Красивый"),
    "normal": (1, "Обычный"),
    "flat": (FLAT_GENERATOR, "Плоский"),
}
GENERATOR_LABELS = {generator: label for generator, label in WORLD_TYPES.values()}
GENERATOR_LABELS[GENERATOR] = "Красивый (холмы, прежний)"
GENERATOR_LABELS[LEGACY_GENERATOR] = "Красивый (старый формат)"
GENERATOR_LABELS[PREV_GENERATOR] = "Красивый (без входов в пещеры)"


def _safe_name(value: str) -> str:
    name = re.sub(r"[^\w -]+", "", str(value), flags=re.UNICODE).strip(" .-_")
    return name[:32] or "Новый мир"


def _read_level(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError("Неверный формат сохранения")
    return value


def list_worlds(root=WORLDS_DIR):
    """Возвращает миры, не загружая чанки и не создавая их."""
    result = []
    if not os.path.isdir(root):
        return result
    try:
        entries = sorted(os.scandir(root), key=lambda e: e.name.lower())
    except OSError:
        return result
    for entry in entries:
        if not entry.is_dir():
            continue
        level = os.path.join(entry.path, "level.dat")
        if not os.path.isfile(level):
            continue
        try:
            data = _read_level(level)
            generator = int(data.get("generator", GENERATOR))
            if generator not in ALL_GENERATORS:
                continue
            result.append({
                "id": entry.name,
                "path": entry.path,
                "name": _safe_name(data.get("name") or entry.name),
                "seed": int(data.get("seed", 1337)),
                "generator": generator,
                "type": GENERATOR_LABELS.get(generator, "Обычный"),
                "updated": float(data.get("saved_at", 0.0)),
            })
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            continue
    return result


def create_world(name, world_type="beautiful", seed=None, root=WORLDS_DIR):
    if world_type not in WORLD_TYPES:
        raise ValueError("Неизвестный тип мира")
    safe = _safe_name(name)
    seed_value = int(seed) if seed not in (None, "") else int(uuid.uuid4().int % 999_999_999) + 1
    generator = WORLD_TYPES[world_type][0]
    os.makedirs(root, exist_ok=True)
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", safe).strip("_").lower() or "world"
    world_id = f"{slug}_{uuid.uuid4().hex[:8]}"
    path = os.path.join(root, world_id)
    os.makedirs(path, exist_ok=False)
    world = World(seed_value, generator)
    meta = {"id": world_id, "path": path, "name": safe, "seed": seed_value,
            "generator": generator, "type": WORLD_TYPES[world_type][1]}
    return world, meta


def save_world(path, name, world, *, day=0, tod=0.0, tod_run=True,
               weather_time=0.0, player=None, hotbar=None, hotbar_counts=None,
               main_inventory=None, main_counts=None, drops=None, gamemode="survival", selected=0):
    """Атомарно сохраняет только отличающиеся от генератора блоки."""
    if not path:
        return False
    os.makedirs(path, exist_ok=True)
    modifications = []
    for (cx, cz), chunk in list(world.chunks.items()):
        if not chunk.modified:
            continue
        base = world._generate(cx, cz, world.seed)
        changed = np.argwhere(chunk.blocks != base)
        for lx, y, lz in changed:
            modifications.append([cx * 16 + int(lx), int(y), cz * 16 + int(lz),
                                  int(chunk.blocks[lx, y, lz])])
    player_data = None
    if player is not None:
        player_data = {
            "pos": [round(float(v), 4) for v in player.pos],
            "yaw": float(player.yaw), "pitch": float(player.pitch),
            "fly": bool(player.fly),
            "health": max(0.0, min(float(getattr(player, "max_health", 20.0)),
                                   float(getattr(player, "health", 20.0)))),
        }
    payload = {
        "format": 4,
        "name": _safe_name(name),
        "seed": int(world.seed),
        "generator": int(world.generator),
        "day": max(0, int(day)),
        "tod": float(tod) % 1.0,
        "run": bool(tod_run),
        "weather_time": max(0.0, float(weather_time)),
        "player": player_data,
        "hotbar": [int(v) for v in hotbar] if hotbar else None,
        "hotbar_counts": [max(0, min(64, int(v))) for v in hotbar_counts[:9]] if hotbar_counts else None,
        "main_inventory": [int(v) for v in main_inventory[:27]] if main_inventory else [0] * 27,
        "main_counts": [max(0, min(64, int(v))) for v in main_counts[:27]] if main_counts else [0] * 27,
        "drops": drops[:512] if isinstance(drops, list) else [],
        "gamemode": gamemode if gamemode in ("survival", "creative") else "survival",
        "selected": max(0, min(8, int(selected))),
        "mods": modifications,
        "saved_at": datetime.now().timestamp(),
    }
    target = os.path.join(path, "level.dat")
    temp = target + ".tmp"
    try:
        with gzip.open(temp, "wt", encoding="utf-8", compresslevel=6) as stream:
            json.dump(payload, stream, separators=(",", ":"), ensure_ascii=False)
        os.replace(temp, target)
    except Exception:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise
    return True


def load_world(path):
    data = _read_level(os.path.join(path, "level.dat"))
    seed = int(data.get("seed", 1337))
    generator = int(data.get("generator", GENERATOR))
    world = World(seed, generator)
    for item in data.get("mods", []):
        if not isinstance(item, list) or len(item) != 4:
            continue
        x, y, z, block = (int(v) for v in item)
        if 0 <= y < H and 0 <= block < len(NAMES):
            world.set_block(x, y, z, block)
    meta = {
        "id": os.path.basename(os.path.normpath(path)),
        "path": path,
        "name": _safe_name(data.get("name") or os.path.basename(path)),
        "seed": seed,
        "generator": generator,
        "type": GENERATOR_LABELS.get(generator, "Обычный"),
    }
    return world, data, meta
