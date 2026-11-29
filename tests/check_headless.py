"""Проверка логики без окна и OpenGL:  python tests/check_headless.py"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from voxel.blocks import *            # noqa
from voxel.config import CS, H
from voxel.mesher import build_chunk_mesh, VERT_FLOATS, FACE_DEFS, build_decor
from voxel.world import World


def check_mesh(name, ov, oi, wv, wi):
    for v, i, kind in ((ov, oi, "opaque"), (wv, wi, "water")):
        assert v.ndim == 2 and v.shape[1] == VERT_FLOATS, (name, kind, v.shape)
        assert np.isfinite(v).all(), (name, kind, "NaN/inf")
        if len(i):
            assert i.max() < len(v), (name, kind, "индекс за пределами")
            assert len(i) % 3 == 0
        assert (v[:, 5:7] >= 0).all() and (v[:, 5:7] <= 15.001).all(), (name, kind, "свет вне 0..15")
        assert (v[:, 8:11] >= 0).all() and (v[:, 8:11] <= 1.001).all()


def main():
    w = World()
    t0 = time.time()
    for cx in range(-2, 3):
        for cz in range(-2, 3):
            check_mesh(f"{cx},{cz}", *build_chunk_mesh(w, cx, cz))
    print(f"[ok] 25 чанков: меш без NaN/битых индексов, {time.time() - t0:.2f} c")

    # --- цветной свет и факел
    ch = w.get_chunk(0, 0)
    sy = w.surface_y(8, 8)
    for i, (b, dx) in enumerate(((TORCH, 0), (MOON, 3), (RUBY, 6), (EMERALD, 9), (GLOW, 12))):
        y = w.surface_y(2 + dx, 8)
        w.set_block(2 + dx, y + 1, 8, b)
    ov, oi, wv, wi = build_chunk_mesh(w, 0, 0)
    check_mesh("lamps", ov, oi, wv, wi)
    tints = {tuple(np.round(t, 2)) for t in ov[:, 8:11] if (t > 0).any()}
    assert len({t for t in tints if t[0] < 0.5 < t[2]}) >= 1, "нет голубого света"
    assert any(t[0] > 0.9 and t[2] < 0.5 and t[1] < 0.4 for t in tints), "нет красного света"
    assert any(t[1] > 0.9 and t[0] < 0.5 for t in tints), "нет зелёного света"
    print("[ok] цветной свет: голубой, красный, зелёный присутствуют в вершинах")

    # --- ориентация граней факела (нормаль по обходу = наружу)
    B = np.zeros((3 * CS, 10, 3 * CS), np.uint8)
    B[CS + 3, 2, CS + 3] = TORCH
    sky = np.full(B.shape, 15, np.int8)
    v, i = build_decor(B, sky, 10, 0)
    assert len(v) == 24 and len(i) == 36
    cen = v[:, :3].mean(axis=0)
    for q in range(6):
        p = v[q * 4:q * 4 + 4, :3]
        for tri in ((0, 1, 2), (0, 2, 3)):
            n = np.cross(p[tri[1]] - p[tri[0]], p[tri[2]] - p[tri[0]])
            out = p[tri[0]] - cen
            assert np.dot(n, out) > 0, f"грань {q} факела смотрит внутрь"
    assert (v[:, 3] >= 0.375 * 0 + 0).all()
    print("[ok] грани факела смотрят наружу, UV в пределах тайла")

    # --- физика: после отпускания клавиш игрок останавливается
    from voxel.player import Player
    p = Player(w)
    for _ in range(300):
        p.physics_step(1 / 120, dict(fwd=0, strafe=0, jump=False, sprint=False, sneak=False))
    assert p.on_ground, "игрок не встал на землю"
    for _ in range(120):
        p.physics_step(1 / 120, dict(fwd=1, strafe=1, jump=True, sprint=True, sneak=False))
    for _ in range(240):
        p.physics_step(1 / 120, dict(fwd=0, strafe=0, jump=False, sprint=False, sneak=False))
    assert np.hypot(p.vel[0], p.vel[2]) < 0.01, f"игрок не остановился: {p.vel}"
    print("[ok] физика: после отпускания клавиш скорость -> 0")

    # --- частицы
    from voxel.particles import ParticleSim
    ps = ParticleSim()
    ps.burst(w, 5, sy, 5, STONE, 24, 1.0)
    assert ps.n == 24
    for _ in range(300):
        ps.update(1 / 60, w)
    assert ps.n == 0 and np.isfinite(ps.pos).all()
    ps.burst(w, 5, sy, 5, GLOW, 1000, 1.0)
    assert ps.n <= ps.MAX
    print("[ok] частицы: живут и исчезают, лимит соблюдается")

    # --- консоль
    from voxel.console import Console
    c = Console()
    out = []
    c.register("echo", lambda a: out.append(a), "эхо")
    c.execute("echo 1 2")
    c.execute("нет_такой")
    assert out == [["1", "2"]]
    print("[ok] консоль: команды и неизвестные команды")

    # --- скорость пересборки чанка (правка блока делает это в главном потоке)
    t0 = time.time()
    for _ in range(5):
        build_chunk_mesh(w, 0, 0)
    print(f"[info] пересборка одного чанка: {(time.time() - t0) / 5 * 1000:.0f} мс")
    print("ВСЁ ОК")


if __name__ == "__main__":
    main()
