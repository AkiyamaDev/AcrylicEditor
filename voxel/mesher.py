"""Свет (небо + цветной свет блоков) и построение меша чанка на numpy.
Вершина: pos3 uv2 sky1 blk1 shade1 tint3 = 11 float."""
import numpy as np

from .blocks import (IS_PLANT, ATLAS_GRID, WATER, LAVA, TORCH, SOLID, TILE_LUT, PALETTE, EMIT_LVL, EMIT_CID, T_TORCH, DOOR, DOOR_TOP, DOOR_OPEN, DOOR_TOP_OPEN, BED, BED_HEAD, PLANKS, DOOR_X, DOOR_TOP_X, DOOR_OPEN_X, DOOR_TOP_OPEN_X)
from .config import CS, H
from .world import World

VERT_FLOATS = 11
FACE_DEFS = []
for _a in range(3):
    for _s in (1, -1):
        FACE_DEFS.append((_a, _s, (_a + 1) % 3, (_a + 2) % 3, _a * 2 + (0 if _s > 0 else 1)))
SHADE_FACE = np.array([0.6, 0.6, 1.0, 0.5, 0.8, 0.8], np.float32)
AO_F = np.array([0.5, 0.68, 0.84, 1.0], np.float32)
NORM_IDX = np.array([0, 1, 2, 0, 2, 3], np.uint32)
FLIP_IDX = np.array([1, 2, 3, 1, 3, 0], np.uint32)
EPS_UV = 0.01


def propagate(L: np.ndarray, opq: np.ndarray, step: int = 1) -> np.ndarray:
    """Заливка света. step=1 — небо (int8); step=16 — «уровень*16 + id цвета» (int16):
    побеждает самый яркий источник, поэтому цвет ближайшей лампы доезжает вместе со светом."""
    base = cur = L
    for _ in range(15):
        d = cur - step
        d[cur < 2 * step] = 0
        n = cur.copy()
        np.maximum(n[1:], d[:-1], out=n[1:])
        np.maximum(n[:-1], d[1:], out=n[:-1])
        np.maximum(n[:, 1:], d[:, :-1], out=n[:, 1:])
        np.maximum(n[:, :-1], d[:, 1:], out=n[:, :-1])
        np.maximum(n[:, :, 1:], d[:, :, :-1], out=n[:, :, 1:])
        np.maximum(n[:, :, :-1], d[:, :, 1:], out=n[:, :, :-1])
        np.copyto(n, base, where=opq)          # непрозрачные свет не принимают
        if np.array_equal(n, cur):
            break
        cur = n
    return cur


def build_faces(B, opq, sky, lvl, pk, emit, cull, yc, lower_top=False):
    vlist, ilist, voff = [], [], 0
    for a, s, u, v, fid in FACE_DEFS:
        d = [0, 0, 0]
        d[a] = s
        em = emit[CS:2 * CS, 1:yc - 1, CS:2 * CS]
        nb = cull[CS + d[0]:2 * CS + d[0], 1 + d[1]:yc - 1 + d[1], CS + d[2]:2 * CS + d[2]]
        lx, ly, lz = np.nonzero(em & ~nb)
        N = len(lx)
        if N == 0:
            continue
        X, Y, Z = lx + CS, ly + 1, lz + CS
        here = B[X, Y, Z]
        tiles = TILE_LUT[here, fid]
        emis = EMIT_LVL[here] > 0
        own_tint = PALETTE[EMIT_CID[here]]
        col, row = (tiles % ATLAS_GRID).astype(np.float32), (tiles // ATLAS_GRID).astype(np.float32)
        tu = np.zeros(3, np.int64)
        tv = np.zeros(3, np.int64)
        tu[u] = 1
        tv[v] = 1
        Fx, Fy, Fz = X + d[0], Y + d[1], Z + d[2]
        skyF = sky[Fx, Fy, Fz].astype(np.float32)
        lvlF = lvl[Fx, Fy, Fz].astype(np.float32)
        pkF = pk[Fx, Fy, Fz]

        order = [(0, 0), (1, 0), (1, 1), (0, 1)] if s > 0 else [(0, 1), (1, 1), (1, 0), (0, 0)]
        verts = np.empty((N, 4, VERT_FLOATS), np.float32)
        aos = []
        for k, (cu, cv) in enumerate(order):
            su, sv = 2 * cu - 1, 2 * cv - 1
            s1 = (Fx + su * tu[0], Fy + su * tu[1], Fz + su * tu[2])
            s2 = (Fx + sv * tv[0], Fy + sv * tv[1], Fz + sv * tv[2])
            cc = (s1[0] + sv * tv[0], s1[1] + sv * tv[1], s1[2] + sv * tv[2])
            o1, o2, oc = opq[s1], opq[s2], opq[cc]
            w1 = (~o1).astype(np.float32)
            w2 = (~o2).astype(np.float32)
            wc = ((~oc) & ~(o1 & o2)).astype(np.float32)
            den = 1.0 + w1 + w2 + wc
            sk = (skyF + sky[s1] * w1 + sky[s2] * w2 + sky[cc] * wc) / den
            bl = (lvlF + lvl[s1] * w1 + lvl[s2] * w2 + lvl[cc] * wc) / den
            best = np.maximum(np.maximum(pkF, pk[s1]), np.maximum(pk[s2], pk[cc]))
            tint = PALETTE[best & 15]
            ao = np.where(o1 & o2, 0, 3 - (o1.astype(np.int16) + o2 + oc)).astype(np.int16)
            aos.append(ao)
            bl = np.where(emis, 15.0, bl)
            shade = np.where(emis, 1.0, SHADE_FACE[fid] * AO_F[ao])
            tint = np.where(emis[:, None], own_tint, tint)

            vec = [lx.astype(np.float32), ly.astype(np.float32), lz.astype(np.float32)]
            vec[a] = vec[a] + (1.0 if s > 0 else 0.0)
            vec[u] = vec[u] + cu
            vec[v] = vec[v] + cv
            if lower_top and a == 1 and s > 0:
                vec[1] = vec[1] - 0.1
            t_u, t_v = (cv, cu) if a == 0 else (cu, cv)
            uu = (col + EPS_UV + t_u * (1 - 2 * EPS_UV)) / ATLAS_GRID
            vv = 1.0 - (row + 1.0 - EPS_UV - t_v * (1 - 2 * EPS_UV)) / ATLAS_GRID
            verts[:, k, 0], verts[:, k, 1], verts[:, k, 2] = vec
            verts[:, k, 3], verts[:, k, 4] = uu, vv
            verts[:, k, 5], verts[:, k, 6], verts[:, k, 7] = sk, bl, shade
            verts[:, k, 8:11] = tint

        flip = (aos[0] + aos[2]) > (aos[1] + aos[3])
        base = (np.arange(N, dtype=np.uint32) * 4 + np.uint32(voff))[:, None]
        idx = np.where(flip[:, None], FLIP_IDX[None, :], NORM_IDX[None, :]).astype(np.uint32) + base
        vlist.append(verts.reshape(-1, VERT_FLOATS))
        ilist.append(idx.reshape(-1))
        voff += N * 4
    if not vlist:
        return np.zeros((0, VERT_FLOATS), np.float32), np.zeros(0, np.uint32)
    return np.concatenate(vlist), np.concatenate(ilist)


# факел: тонкий столбик 4/16 x 11/16 x 4/16 в центре клетки
TORCH_LO = np.array([0.375, 0.0, 0.375], np.float32)
TORCH_HI = np.array([0.625, 0.6875, 0.625], np.float32)


def build_decor(B, sky, yc, voff):
    """Меш факелов. Возвращает (verts, idx) или None."""
    lx, ly, lz = np.nonzero(B[CS:2 * CS, 1:yc - 1, CS:2 * CS] == TORCH)
    N = len(lx)
    if N == 0:
        return None
    skyv = sky[lx + CS, ly + 1, lz + CS].astype(np.float32)
    tint = PALETTE[EMIT_CID[TORCH]]
    r, c = divmod(T_TORCH, ATLAS_GRID)
    vl, il = [], []
    for a, s, u, v, fid in FACE_DEFS:
        verts = np.empty((N, 4, VERT_FLOATS), np.float32)
        order = [(0, 0), (1, 0), (1, 1), (0, 1)] if s > 0 else [(0, 1), (1, 1), (1, 0), (0, 0)]
        for k, (cu, cv) in enumerate(order):
            pos = np.zeros(3, np.float32)
            pos[a] = TORCH_HI[a] if s > 0 else TORCH_LO[a]
            pos[u] = TORCH_HI[u] if cu else TORCH_LO[u]
            pos[v] = TORCH_HI[v] if cv else TORCH_LO[v]
            verts[:, k, 0] = lx + pos[0]
            verts[:, k, 1] = ly + pos[1]
            verts[:, k, 2] = lz + pos[2]
            if a == 1:                                  # верх/низ: область огонька
                px, py = 6.0 + cu * 4.0, 5.0 + cv * 3.0
            else:                                       # бока: столбик целиком
                hl = cu if a == 2 else cv               # вдоль горизонтальной оси
                px, py = 6.0 + hl * 4.0, 16.0 - pos[1] * 16.0
            px = min(max(px, 6.0 + EPS_UV), 10.0 - EPS_UV)
            py = min(max(py, 5.0 + EPS_UV), 16.0 - EPS_UV)
            verts[:, k, 3] = (c * 16 + px) / (16 * ATLAS_GRID)
            verts[:, k, 4] = 1.0 - (r * 16 + py) / (16 * ATLAS_GRID)
            verts[:, k, 5], verts[:, k, 6] = skyv, 13.0
            verts[:, k, 7] = SHADE_FACE[fid] * 0.6 + 0.4
            verts[:, k, 8:11] = tint
        base = (np.arange(N, dtype=np.uint32) * 4 + np.uint32(voff))[:, None]
        il.append((NORM_IDX[None, :] + base).reshape(-1))
        vl.append(verts.reshape(-1, VERT_FLOATS))
        voff += N * 4
    return np.concatenate(vl), np.concatenate(il)


def build_plants(B, sky, pk, yc, voff):
    """Two crossing diagonals per plant. Share vertices between windings."""
    x, y, z = np.nonzero(IS_PLANT[B[CS:2*CS, 1:yc-1, CS:2*CS]])
    if not len(x):
        return None
    cell = (x + CS, y + 1, z + CS)
    row, col = np.divmod(TILE_LUT[B[cell], 0], ATLAS_GRID)
    light = pk[cell]
    verts = np.empty((len(x), 2, 4, VERT_FLOATS), np.float32)
    for plane in (0, 1):
        for k, (u, v) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
            vert = verts[:, plane, k]
            vert[:, 0] = x + 0.05 + 0.9 * u
            vert[:, 1] = y + v
            vert[:, 2] = z + 0.05 + 0.9 * (1-u if plane else u)
            vert[:, 3] = (col + EPS_UV + u * (1-2*EPS_UV)) / ATLAS_GRID
            vert[:, 4] = 1 - (row + EPS_UV + (1-v) * (1-2*EPS_UV)) / ATLAS_GRID
            vert[:, 5] = sky[cell]
            vert[:, 6] = light >> 4
            vert[:, 7] = 0.78 + 0.18 * v
            vert[:, 8:] = PALETTE[light & 15]
    base = np.arange(2 * len(x), dtype=np.uint32)[:, None] * 4 + np.uint32(voff)
    idx = base + np.concatenate((NORM_IDX, NORM_IDX[::-1]))
    return verts.reshape(-1, VERT_FLOATS), idx.ravel()



SPECIAL_IDS = (DOOR, DOOR_TOP, DOOR_OPEN, DOOR_TOP_OPEN, BED, BED_HEAD,
               DOOR_X, DOOR_TOP_X, DOOR_OPEN_X, DOOR_TOP_OPEN_X)
SPECIAL_MASK = np.zeros(len(SOLID), dtype=bool)
SPECIAL_MASK[list(SPECIAL_IDS)] = True


def build_specials(B, sky, lvl, yc, voff):
    """Minecraft-like thin doors and raised beds, emitted as individual cuboids."""
    cells = B[CS:2*CS, 1:yc-1, CS:2*CS]
    lx, ly, lz = np.nonzero(SPECIAL_MASK[cells])
    if not len(lx):
        return None
    all_vertices, all_indices = [], []
    vertex_offset = int(voff)

    def add_box(base, cell, lo, hi, side_tile, top_tile=None):
        nonlocal vertex_offset
        top_tile = side_tile if top_tile is None else top_tile
        base = np.asarray(base, np.float32)
        lo = np.asarray(lo, np.float32)
        hi = np.asarray(hi, np.float32)
        verts = np.empty((6, 4, VERT_FLOATS), np.float32)
        for fid, (a, sign, u, v, _face_id) in enumerate(FACE_DEFS):
            order = ((0,0),(1,0),(1,1),(0,1)) if sign > 0 else ((0,1),(1,1),(1,0),(0,0))
            tile = int(top_tile if a == 1 and sign > 0 else side_tile)
            row, col = divmod(tile, ATLAS_GRID)
            for k, (cu, cv) in enumerate(order):
                point = np.zeros(3, np.float32)
                point[a] = hi[a] if sign > 0 else lo[a]
                point[u] = lo[u] + (hi[u] - lo[u]) * cu
                point[v] = lo[v] + (hi[v] - lo[v]) * cv
                verts[fid, k, 0:3] = base + point
                tu, tv = (cv, cu) if a == 0 else (cu, cv)
                verts[fid, k, 3] = (col + EPS_UV + tu * (1 - 2*EPS_UV)) / ATLAS_GRID
                verts[fid, k, 4] = 1.0 - (row + 1.0 - EPS_UV - tv * (1 - 2*EPS_UV)) / ATLAS_GRID
                verts[fid, k, 5] = float(sky[cell])
                verts[fid, k, 6] = float(lvl[cell])
                verts[fid, k, 7] = float(SHADE_FACE[fid])
                verts[fid, k, 8:11] = PALETTE[EMIT_CID[block]]
        ids = []
        for face in range(6):
            first = vertex_offset + face * 4
            ids.extend((first, first+1, first+2, first, first+2, first+3))
        all_vertices.append(verts.reshape(-1, VERT_FLOATS))
        all_indices.append(np.asarray(ids, np.uint32))
        vertex_offset += 24

    for x0, y0, z0 in zip(lx, ly, lz):
        block = int(cells[x0, y0, z0])
        cell = (int(x0)+CS, int(y0)+1, int(z0)+CS)
        base = np.array([x0, y0, z0], np.float32)
        if block in (DOOR, DOOR_TOP, DOOR_OPEN_X, DOOR_TOP_OPEN_X):
            # Panel facing along X; its thickness is in Z. Open-X uses this
            # perpendicular orientation after swinging around the hinge.
            add_box(base, cell, (0.025,0.0,0.055), (0.975,1.0,0.145), 35)
            # Recessed centre panel and raised timber frame.
            add_box(base, cell, (0.19,0.22,0.145), (0.81,0.78,0.17), 9)
            for xa, xb, ya, yb in ((0.07,0.16,0.06,0.94), (0.84,0.93,0.06,0.94),
                                   (0.16,0.84,0.07,0.15), (0.16,0.84,0.85,0.93)):
                add_box(base, cell, (xa,ya,0.14), (xb,yb,0.20), 35)
            # A small metal handle faces the +Z side of this panel.
            add_box(base, cell, (0.72,0.43,0.18), (0.81,0.55,0.235), 3)
        elif block in (DOOR_OPEN, DOOR_TOP_OPEN, DOOR_X, DOOR_TOP_X):
            # Panel facing along Z; its thickness is in X.
            add_box(base, cell, (0.055,0.0,0.025), (0.145,1.0,0.975), 35)
            add_box(base, cell, (0.145,0.22,0.19), (0.17,0.78,0.81), 9)
            for za, zb, ya, yb in ((0.07,0.16,0.06,0.94), (0.84,0.93,0.06,0.94),
                                   (0.16,0.84,0.07,0.15), (0.16,0.84,0.85,0.93)):
                add_box(base, cell, (0.14,ya,za), (0.20,yb,zb), 35)
            # Handle on the +X face.
            add_box(base, cell, (0.18,0.43,0.72), (0.235,0.55,0.81), 3)
        else:
            # Two bed halves share the same axis. Detect the direction from the
            # paired BED/BED_HEAD cell so the pillow is always at the head end.
            gx, gy, gz = int(x0)+CS, int(y0)+1, int(z0)+CS
            head_dir = None
            if block == BED:
                candidates = (((1,0), B[gx+1,gy,gz]), ((-1,0), B[gx-1,gy,gz]),
                              ((0,1), B[gx,gy,gz+1]), ((0,-1), B[gx,gy,gz-1]))
                head_dir = next((d for d, b2 in candidates if int(b2) == BED_HEAD), None)
            else:
                candidates = (((1,0), B[gx-1,gy,gz]), ((-1,0), B[gx+1,gy,gz]),
                              ((0,1), B[gx,gy,gz-1]), ((0,-1), B[gx,gy,gz+1]))
                head_dir = next((d for d, b2 in candidates if int(b2) == BED), None)
            if head_dir is None:
                head_dir = (1, 0)
            dx, dz = head_dir
            is_head = block == BED_HEAD
            # Low wooden frame and a soft raised mattress in each half.
            add_box(base, cell, (0.035,0.10,0.035), (0.965,0.24,0.965), 9, 9)
            add_box(base, cell, (0.025,0.24,0.025), (0.975,0.43,0.975), 36, 36)
            # Only the outside end of each half gets legs; the centre seam stays clean.
            if dx:
                outer_x = (0.79,0.93) if dx * (1 if is_head else -1) > 0 else (0.07,0.21)
                for pz in (0.10, 0.78):
                    add_box(base, cell, (outer_x[0],0.0,pz), (outer_x[1],0.16,pz+0.12), 9, 9)
            else:
                outer_z = (0.79,0.93) if dz * (1 if is_head else -1) > 0 else (0.07,0.21)
                for px in (0.10, 0.78):
                    add_box(base, cell, (px,0.0,outer_z[0]), (px+0.12,0.16,outer_z[1]), 9, 9)
            if is_head:
                if dx > 0:
                    pillow = (0.70,0.43,0.12, 0.94,0.54,0.88)
                elif dx < 0:
                    pillow = (0.06,0.43,0.12, 0.30,0.54,0.88)
                elif dz > 0:
                    pillow = (0.12,0.43,0.70, 0.88,0.54,0.94)
                else:
                    pillow = (0.12,0.43,0.06, 0.88,0.54,0.30)
                add_box(base, cell, pillow[:3], pillow[3:], 36, 36)
    return np.concatenate(all_vertices), np.concatenate(all_indices)

def _build_chunk_mesh_from_buffer(B):
    """Собирает меш по уже скопированному 3x3 snapshot без обращения к миру."""
    B[:, 0, :] = 3                                     # дно мира (камень)
    top = int(np.nonzero(B.any(axis=(0, 2)))[0].max())
    yc = min(top + 3, H + 2)
    B = np.ascontiguousarray(B[:, :yc])

    # Doors and beds have their own low/thin geometry; exclude them from cube meshing.
    opq = SOLID[B] & ~SPECIAL_MASK[B]
    top_opq = np.logical_or.accumulate(opq[:, ::-1, :], axis=1)[:, ::-1, :]
    wcount = np.cumsum(((B == WATER) | (B == LAVA))[:, ::-1, :], axis=1, dtype=np.int16)[:, ::-1, :]
    sky = np.where(top_opq, 0, np.maximum(15 - wcount, 0)).astype(np.int8)   # вода гасит свет
    sky = propagate(sky, opq, 1)
    elv = EMIT_LVL[B]
    if elv.any():
        pk = propagate(np.where(elv > 0, elv * 16 + EMIT_CID[B], 0).astype(np.int16), opq, 16)
        lvl = (pk >> 4).astype(np.int8)
    else:
        pk = np.zeros(sky.shape, np.int16)
        lvl = np.zeros_like(sky)

    ov, oi = build_faces(B, opq, sky, lvl, pk, opq, opq, yc)
    dec = build_decor(B, sky, yc, len(ov))
    if dec is not None:
        ov, oi = np.concatenate([ov, dec[0]]), np.concatenate([oi, dec[1]])
    plants = build_plants(B, sky, pk, yc, len(ov))
    if plants is not None:
        ov, oi = np.concatenate([ov, plants[0]]), np.concatenate([oi, plants[1]])
    special = build_specials(B, sky, lvl, yc, len(ov))
    if special is not None:
        ov, oi = np.concatenate([ov, special[0]]), np.concatenate([oi, special[1]])
    fluids = (B == WATER) | (B == LAVA)
    wv, wi = build_faces(B, opq, sky, lvl, pk, fluids, opq | fluids, yc, lower_top=True)
    return ov, oi, wv, wi


def _chunk_snapshot(world: World, cx: int, cz: int):
    """Копия 3x3 чанков. Генерация недостающих идёт БЕЗ общей блокировки (иначе главный поток
    ждал воркер); под коротким локом остаётся лишь копирование готовых массивов."""
    B = np.zeros((3 * CS, H + 2, 3 * CS), np.uint8)
    chunks = {(dx, dz): world.get_chunk(cx + dx, cz + dz) for dx in (-1, 0, 1) for dz in (-1, 0, 1)}
    with world.lock:
        version = chunks[(0, 0)].version
        for (dx, dz), chunk in chunks.items():
            B[(dx + 1) * CS:(dx + 2) * CS, 1:H + 1, (dz + 1) * CS:(dz + 2) * CS] = chunk.blocks
    return B, version


def build_chunk_mesh(world: World, cx: int, cz: int):
    B, _ = _chunk_snapshot(world, cx, cz)
    return _build_chunk_mesh_from_buffer(B)


def build_chunk_mesh_versioned(world: World, cx: int, cz: int):
    """Worker helper: returns mesh + central chunk version from the same snapshot."""
    B, version = _chunk_snapshot(world, cx, cz)
    return _build_chunk_mesh_from_buffer(B), version
