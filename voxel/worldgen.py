"""Генерация рельефа: шум, вода, песок, деревья."""
from functools import lru_cache
from math import floor
import math
import random

import numpy as np

from .blocks import (AIR, GRASS, DIRT, STONE, SAND, WOOD, LEAVES, WATER, SNOW, MUD,
                     TUFT, POPPY, DAISY, REED, DRY_GRASS, FERN)
from .config import CS, H, SEA_LEVEL, SEED


def _hash(ix, iz, seed):
    # Cast before multiplying: numpy 2 rejects out-of-range Python scalars.
    ix, iz = ix.astype(np.uint32), iz.astype(np.uint32)
    h = ix * np.uint32(374761393) + iz * np.uint32(668265263) + np.uint32((int(seed) * 1442695041) & 0xFFFFFFFF)
    h = ((h ^ (h >> 13)) * np.uint32(1274126177))
    h ^= (h >> 16)
    return (h & 0xFFFFFF) / float(0x1000000)


def _vnoise(x, z, seed):
    x0, z0 = np.floor(x), np.floor(z)
    fx, fz = x - x0, z - z0
    x0, z0 = x0.astype(np.int64), z0.astype(np.int64)
    u = fx * fx * (3 - 2 * fx)
    v = fz * fz * (3 - 2 * fz)
    a, b = _hash(x0, z0, seed), _hash(x0 + 1, z0, seed)
    c, d = _hash(x0, z0 + 1, seed), _hash(x0 + 1, z0 + 1, seed)
    top = a + (b - a) * u
    bot = c + (d - c) * u
    return top + (bot - top) * v


def _fbm(x, z, octaves, seed):
    total, amp, norm, f = 0.0, 1.0, 0.0, 1.0
    for i in range(octaves):
        total = total + amp * _vnoise(x * f, z * f, seed + i * 17)
        norm += amp
        amp *= 0.5
        f *= 2.0
    return total / norm


def generate_legacy(cx: int, cz: int, SEED: int = SEED) -> np.ndarray:
    SEED = int(SEED) & 0xFFFFFFFF
    ar = np.arange(CS)
    wxi = np.broadcast_to((cx * CS + ar)[:, None], (CS, CS)).astype(np.int64)
    wzi = np.broadcast_to((cz * CS + ar)[None, :], (CS, CS)).astype(np.int64)
    wx, wz = wxi.astype(np.float64), wzi.astype(np.float64)

    base = _fbm(wx * 0.007, wz * 0.007, 5, SEED)
    mount = _fbm(wx * 0.013 + 37.2, wz * 0.013 - 11.7, 4, SEED + 101)
    detail = _fbm(wx * 0.05, wz * 0.05, 2, SEED + 7)
    h = 8 + base * 24 + (mount ** 2.2) * 26 + detail * 3
    height = np.clip(h.astype(np.int32), 3, H - 12)

    y = np.arange(H, dtype=np.int32)[None, :, None]
    hh = height[:, None, :]
    sandy = hh <= SEA_LEVEL + 1
    b = np.where(y <= hh - 4, STONE, 0)
    b = np.where((y > hh - 4) & (y < hh), np.where(sandy, SAND, DIRT), b)
    b = np.where(y == hh, np.where(sandy, SAND, GRASS), b)
    b = np.where((y > hh) & (y <= SEA_LEVEL), WATER, b)
    b = np.ascontiguousarray(b.astype(np.uint8))
    b[:, 0, :] = STONE

    # деревья — только вдали от границы чанка, чтобы крона не вылезала в соседний
    tr = _hash(wxi, wzi, SEED + 999)
    ok = (tr < 0.010) & (height > SEA_LEVEL + 1)
    ok[:2, :] = ok[CS - 2:, :] = False
    ok[:, :2] = ok[:, CS - 2:] = False
    for lx, lz in np.argwhere(ok):
        h0 = int(height[lx, lz])
        top = h0 + 4 + int(tr[lx, lz] * 1000) % 3
        if top + 2 >= H:
            continue
        b[lx, h0 + 1:top + 1, lz] = WOOD
        for dy in range(-2, 2):
            r = 2 if dy <= 0 else 1
            for dx in range(-r, r + 1):
                for dz in range(-r, r + 1):
                    if abs(dx) == r and abs(dz) == r and r == 2 and dy == 0:
                        continue
                    xx, zz, yy = lx + dx, lz + dz, top + dy
                    if b[xx, yy, zz] == AIR:
                        b[xx, yy, zz] = LEAVES
    return b


# World format v2. Keep the column sampler and the ordered stamps in sync with
# mobile/terrain.js. Value noise is interpolated in binary64, not float32.
(SNOW, MUD, BIRCH, BIRCH_LEAVES, SPRUCE, NEEDLES, WILLOW, WILLOW_LEAVES,
 CACTUS, TUFT, POPPY, DAISY, REED, DRY_GRASS, FERN, ICE) = range(15, 31)
_MASK = 0xffffffff


def _bits(x, z, s):
    h = (x * 374761393 + z * 668265263 + s) & _MASK
    h = ((h ^ (h >> 16)) * 0x85ebca6b) & _MASK
    h = ((h ^ (h >> 13)) * 0xc2b2ae35) & _MASK
    return h ^ (h >> 16)


@lru_cache(8192)
def _lattice(x, z, s):
    return (_bits(x, z, s) >> 8) / 16777216


def _noise(x, z, scale, s):
    i, j = int(x // scale), int(z // scale)
    u, v = (x-i*scale)/scale, (z-j*scale)/scale
    u, v = u*u*(3-2*u), v*v*(3-2*v)
    a, c = _lattice(i,j,s), _lattice(i,j+1,s)
    a += (_lattice(i+1,j,s)-a)*u
    c += (_lattice(i+1,j+1,s)-c)*u
    return a+(c-a)*v


@lru_cache(512)
def _site(i,j,s):
    h = _bits(i,j,s+13)
    # Распределение биомов: болота занимают около 8% карты.
    roll = (h >> 24) % 100
    natural = 0 if roll < 42 else 1 if roll < 67 else 2 if roll < 75 else 3
    b = {(0,0):0, (1,0):1, (0,1):3, (-1,0):0}.get((i,j), natural)
    return 8+72*i+(h&15)-8, 8+72*j+((h>>4)&15)-8, b


def _climate(x,z,s):
    # Overlapping radial influences, rather than hard cell height presets.
    u = x+16*(_noise(x,z,43,s+31)-0.5)
    v = z+16*(_noise(x,z,43,s+32)-0.5)
    i,j = floor((u-8)/72+0.5), floor((v-8)/72+0.5)
    w = [0.,0.,0.,0.]
    for a in range(i-1,i+2):
        for c in range(j-1,j+2):
            xx,zz,b = _site(a,c,s)
            k = 4900-(xx-u)*(xx-u)-(zz-v)*(zz-v)
            if k>0:
                w[b] += k*k
    return w


def biome_weights(x, z, seed=SEED):
    """Нормированные веса четырёх биомов для плавных переходов."""
    w = _climate(float(x), float(z), int(seed) & _MASK)
    total = sum(w)
    if total <= 0.0:
        return (1.0, 0.0, 0.0, 0.0)
    return tuple(v / total for v in w)


def _blend_biome(weights, x, z, seed):
    """Органично смешивает типы поверхности и деревьев в переходной зоне.

    Низкочастотный шум не даёт границе биомов выглядеть прямой линией и
    не создаёт шум из отдельных случайных блоков.
    """
    total = sum(weights)
    if total <= 0.0:
        return 0
    value = _noise(x, z, 22, seed + 68)
    threshold = 0.0
    for biome, weight in enumerate(weights):
        threshold += weight / total
        if value <= threshold:
            return biome
    return max(range(4), key=weights.__getitem__)


def biome_at(x,z,seed=SEED):
    w = _climate(floor(x),floor(z),int(seed)&_MASK)
    return w.index(max(w))


def _column(x,z,s):
    w = _climate(x,z,s)
    # Высота уже смешивается взвешенно; поверхность и декор тоже плавно
    # перемешиваются в полосе перехода, а не переключаются по одной линии.
    b = _blend_biome(w, x, z, s)
    n = _noise(x,z,34,s+51)
    f = _noise(x,z,13,s+52)
    phase = (x+0.35*z+16*n)%30
    # Taller terrain profile: broad valleys plus much higher mountain ranges.
    h = floor(2.75 * (w[0]*(26+5*n+2*f) + w[1]*(21+21*n+4*f) +
                      w[2]*(20+6*n+2*f) + w[3]*(25+4*n+0.42*abs(phase-15))) /
              (w[0]+w[1]+w[2]+w[3]))
    path = abs(_noise(x,z,32,s+60)-0.5)<0.045
    top = (DIRT if path else GRASS, SNOW, MUD, SAND)[b]
    return b,h,top,path


def _stamp(put,x,z,y,b,h):
    # put(x,y,z,id,foliage); all stamps fit in a 4-column halo.
    dx,dz = ((1,0),(0,1),(-1,0),(0,-1))[h&3]
    birch = b==0 and (h>>4)%3==0
    wood,leaf = ((BIRCH,BIRCH_LEAVES) if birch else (WOOD,LEAVES),
                 (SPRUCE,NEEDLES),(WILLOW,WILLOW_LEAVES),(CACTUS,0))[b]
    height = (5+birch,8,5,4)[b]+(h>>8)%3
    t = y+height
    for yy in range(y+1,t+1):
        put(x,yy,z,wood,False)
    if b==3:
        for side in (1,-1):
            yy = t-2-(side<0)
            put(x+side*dx,yy,z+side*dz,wood,False)
            put(x+side*dx,yy+1,z+side*dz,wood,False)
        return
    if b!=1 and not birch:
        put(x+dx,t-2,z+dz,wood,False)
    radii = ((1,2,2,1,1) if birch else (2,3,3,2,1),
             (3,2,1,2,2,1,1,0), (2,3,3,2,1))[b]
    for layer,r in enumerate(radii):
        yy = t+2-len(radii)+layer
        ox = dx if layer>=2 and b!=1 else 0
        oz = dz if layer>=2 and b!=1 else 0
        for i in range(-r,r+1):
            for j in range(-r,r+1):
                d = i*i+j*j
                if d>r*r+1:
                    continue
                xx,zz = x+i+ox,z+j+oz
                put(xx,yy,zz,leaf,True)
                if b==2 and layer==1 and d>=8:
                    for drop in range(1,2+(_bits(xx,zz,h)%3)):
                        put(xx,yy-drop,zz,leaf,True)


def generate_chunk_v2(cx:int,cz:int,SEED:int=SEED) -> np.ndarray:
    s = int(SEED)&_MASK
    x0,z0 = int(cx)*CS,int(cz)*CS
    out = np.zeros((CS,H,CS),np.uint8)
    for i in range(CS):
        for j in range(CS):
            x,z = x0+i,z0+j
            b,h,top,path = _column(x,z,s)
            col = out[i,:,j]
            col[:h-3] = STONE
            col[h-3:h] = SAND if b==3 else DIRT
            col[h] = top
            if h<SEA_LEVEL:
                col[h+1:SEA_LEVEL+1] = WATER
                if b==1:
                    col[SEA_LEVEL] = ICE
            n = _bits(x,z,s+93)%100
            if (x-8)**2+(z-8)**2<9:
                continue
            if b==2 and h>=SEA_LEVEL-1 and n<9:
                col[h+1:h+2+(n%3)] = REED
            elif b==2 and h>=SEA_LEVEL and n<15:
                col[h+1] = FERN
            elif b==3 and n<5:
                col[h+1] = DRY_GRASS
            elif b==0 and not path and n<18:
                col[h+1] = POPPY if n==0 else DAISY if n<3 else FERN if n<6 else TUFT

    def put(x,y,z,block,leaf):
        i,j = x-x0,z-z0
        if 0<=i<CS and 0<=j<CS and (not leaf or out[i,y,j] in (AIR,TUFT,FERN,REED,DRY_GRASS,POPPY,DAISY)):
            out[i,y,j] = block

    # Wider underground chambers connect the winding passages into discoverable caves.
    for ci in range((x0-4)//32, (x0+CS+3)//32+1):
        for cj in range((z0-4)//32, (z0+CS+3)//32+1):
            code = _bits(ci, cj, s+0x6C31)
            cx, cz = ci*32+16, cj*32+16
            cy = 18 + ((code >> 8) % 42)
            radius = 3 + ((code >> 19) % 3)
            for dx in range(-radius, radius+1):
                for dy in range(-radius, radius+1):
                    for dz in range(-radius, radius+1):
                        if dx*dx + dy*dy + dz*dz > radius*radius:
                            continue
                        lx, lz, yy = cx+dx-x0, cz+dz-z0, cy+dy
                        if 0 <= lx < CS and 0 <= lz < CS and 6 < yy < H-8:
                            if out[lx, yy, lz] in (STONE, DIRT):
                                out[lx, yy, lz] = AIR

    # Jittered root cells; apply overlapping stamps in absolute cell order.
    for i in range((x0-4)//7,(x0+CS+3)//7+1):
        for j in range((z0-4)//7,(z0+CS+3)//7+1):
            h = _bits(i,j,s+102)
            x,z = i*7+(h&7)%5+1,j*7+((h>>3)&7)%5+1
            if not (x0-4<=x<x0+CS+4 and z0-4<=z<z0+CS+4) or (x-8)**2+(z-8)**2<144:
                continue
            b,y,_,path = _column(x,z,s)
            chance = (0.16+0.78*_noise(x,z,27,s+111),0.67,0.57,0.35)[b]
            if (h>>16)/65536<chance and y>=SEA_LEVEL and not (b==0 and path):
                _stamp(put,x,z,y,b,_bits(i,j,s+104))
    return out



_CAVE_CELL = 48
_CAVE_MAX_STEPS = 150
_CARVABLE = np.array([STONE, DIRT, GRASS, SAND, SNOW, MUD], np.uint8)
_PLANTS = np.array([TUFT, POPPY, DAISY, REED, DRY_GRASS, FERN], np.uint8)


def _make_worm(ci, cj, s, height_at):
    """Пещера как в Майнкрафте: червь начинается ВХОДОМ на поверхности и уходит вглубь.

    Полностью детерминирован по (ячейка, seed), поэтому соседние чанки независимо
    вырезают свои части одного и того же тоннеля без швов. Возвращает (точки, bbox) или None.
    """
    rng = random.Random(((ci * 73856093) ^ (cj * 19349663) ^ (s * 83492791) ^ 0x51ED) & 0xFFFFFFFF)
    if rng.random() > 0.45:
        return None
    sx = ci * _CAVE_CELL + rng.randrange(_CAVE_CELL)
    sz = cj * _CAVE_CELL + rng.randrange(_CAVE_CELL)
    h = height_at(sx, sz, s)
    if h < SEA_LEVEL + 2:          # вход только на суше, не под водой
        return None
    yaw = rng.random() * math.tau
    pitch = -rng.uniform(0.28, 0.5)  # сначала идём вниз под наклоном
    turn = 0.0
    x, y, z = sx + 0.5, h + 1.0, sz + 0.5
    base_r = rng.uniform(1.9, 2.8)
    phase = rng.random() * 6.28
    steps = rng.randrange(95, _CAVE_MAX_STEPS)
    pts = []
    for k in range(steps):
        flare = 1.0 + max(0.0, (7 - k) * 0.07)   # воронка у входа
        rr = base_r * (0.82 + 0.28 * math.sin(k * 0.21 + phase)) * flare
        pts.append((x, y, z, rr))
        turn = turn * 0.88 + rng.uniform(-0.14, 0.14)
        yaw += turn
        depth = h - y
        target = -0.22 if depth < 22 else (0.0 if y > 16 else 0.35)
        pitch += (target - pitch) * 0.09 + rng.uniform(-0.07, 0.07)
        pitch = max(-0.6, min(0.45, pitch))
        step = 1.15
        x += math.cos(yaw) * math.cos(pitch) * step
        y += math.sin(pitch) * step
        z += math.sin(yaw) * math.cos(pitch) * step
        if y < 10.0:
            y = 10.0
    arr = np.array(pts, np.float64)
    pad = float(arr[:, 3].max()) + 2.0
    bbox = (arr[:, 0].min() - pad, arr[:, 0].max() + pad, arr[:, 2].min() - pad, arr[:, 2].max() + pad)
    return arr, bbox


@lru_cache(maxsize=2048)
def _surface_worm(ci, cj, s):
    return _make_worm(ci, cj, s, lambda x, z, sd: _column(x, z, sd)[1])


def _carve_surface_caves(out, surf, x0, z0, s, worm_fn=None):
    worm_fn = worm_fn or _surface_worm
    reach = (_CAVE_MAX_STEPS * 12 // 10) // _CAVE_CELL + 2
    cci, ccj = x0 // _CAVE_CELL, z0 // _CAVE_CELL
    carved = False
    land = (surf >= SEA_LEVEL)[:, None, :]       # под океаном не рубим, чтобы не пробить дно
    for ci in range(cci - reach, cci + reach + 1):
        for cj in range(ccj - reach, ccj + reach + 1):
            worm = worm_fn(ci, cj, s)
            if worm is None:
                continue
            arr, (bx0, bx1, bz0, bz1) = worm
            if bx1 < x0 or bx0 > x0 + CS or bz1 < z0 or bz0 > z0 + CS:
                continue
            for px, py, pz, rr in arr:
                if px + rr < x0 or px - rr > x0 + CS or pz + rr < z0 or pz - rr > z0 + CS:
                    continue
                ix0, ix1 = max(0, int(math.floor(px - rr)) - x0), min(CS, int(math.ceil(px + rr)) - x0 + 1)
                iz0, iz1 = max(0, int(math.floor(pz - rr)) - z0), min(CS, int(math.ceil(pz + rr)) - z0 + 1)
                iy0, iy1 = max(7, int(math.floor(py - rr))), min(H - 8, int(math.ceil(py + rr)) + 1)
                if ix0 >= ix1 or iz0 >= iz1 or iy0 >= iy1:
                    continue
                gx = (np.arange(ix0, ix1) + x0 + 0.5 - px)[:, None, None]
                gy = (np.arange(iy0, iy1) + 0.5 - py)[None, :, None]
                gz = (np.arange(iz0, iz1) + z0 + 0.5 - pz)[None, None, :]
                mask = (gx * gx + (gy * 1.15) ** 2 + gz * gz) <= rr * rr
                region = out[ix0:ix1, iy0:iy1, iz0:iz1]
                mask &= np.isin(region, _CARVABLE) & land[ix0:ix1, :, iz0:iz1]
                if mask.any():
                    region[mask] = AIR
                    carved = True
    if carved:
        # растения, оставшиеся без опоры над вырезанным входом, убираем
        for _ in range(3):
            above = out[:, 1:, :]
            m = np.isin(above, _PLANTS) & (out[:, :-1, :] == AIR)
            if not m.any():
                break
            above[m] = AIR


def generate_chunk_v5(cx:int,cz:int,SEED:int=SEED) -> np.ndarray:
    """Как generate_chunk, плюс пещеры с входами на поверхности."""
    return generate_chunk(cx, cz, SEED, surface_caves=True)




def generate_chunk(cx:int,cz:int,SEED:int=SEED,surface_caves:bool=False) -> np.ndarray:
    s = int(SEED)&_MASK
    x0,z0 = int(cx)*CS,int(cz)*CS
    out = np.zeros((CS,H,CS),np.uint8)
    surf = np.zeros((CS,CS),np.int32)
    for i in range(CS):
        for j in range(CS):
            x,z = x0+i,z0+j
            b,h,top,path = _column(x,z,s)
            surf[i,j] = h
            col = out[i,:,j]
            col[:h-3] = STONE
            col[h-3:h] = SAND if b==3 else DIRT
            col[h] = top
            if h<SEA_LEVEL:
                col[h+1:SEA_LEVEL+1] = WATER
                if b==1:
                    col[SEA_LEVEL] = ICE
            n = _bits(x,z,s+93)%100
            if (x-8)**2+(z-8)**2<9:
                continue
            if b==2 and h>=SEA_LEVEL-1 and n<9:
                col[h+1:h+2+(n%3)] = REED
            elif b==2 and h>=SEA_LEVEL and n<15:
                col[h+1] = FERN
            elif b==3 and n<5:
                col[h+1] = DRY_GRASS
            elif b==0 and not path and n<18:
                col[h+1] = POPPY if n==0 else DAISY if n<3 else FERN if n<6 else TUFT

    def put(x,y,z,block,leaf):
        i,j = x-x0,z-z0
        if 0<=i<CS and 0<=j<CS and (not leaf or out[i,y,j] in (AIR,TUFT,FERN,REED,DRY_GRASS,POPPY,DAISY)):
            out[i,y,j] = block

    # Deterministic winding cave systems. Each 32x32 region owns one tunnel;
    # a small margin is processed so tunnels continue seamlessly across chunks.
    for ci in range((x0-48)//48, (x0+CS+47)//48+1):
        for cj in range((z0-48)//48, (z0+CS+47)//48+1):
            hcode = _bits(ci, cj, s+0x5A17)
            sx = ci*48 + (hcode & 47)
            sz = cj*48 + ((hcode >> 5) & 47)
            sy = 12 + ((hcode >> 10) % 58)
            angle = ((hcode >> 18) & 65535) / 65535.0 * math.tau
            slope = (((hcode >> 3) & 255) / 255.0 - 0.5) * 0.22
            length = 28 + ((hcode >> 26) & 15)
            radius = 1.4 + ((hcode >> 14) & 7) * 0.085
            for step in range(length):
                t = step * 0.72
                px = int(round(sx + math.cos(angle)*t + math.sin(step*0.17+hcode%13)*2.0))
                pz = int(round(sz + math.sin(angle)*t + math.cos(step*0.13+hcode%17)*2.0))
                py = int(round(sy + slope*t + math.sin(step*0.11+hcode%7)*2.5))
                rr = int(math.ceil(radius))
                for dx in range(-rr, rr+1):
                    for dy in range(-rr, rr+1):
                        for dz in range(-rr, rr+1):
                            if dx*dx + dy*dy + dz*dz > radius*radius:
                                continue
                            xx, yy, zz = px+dx, py+dy, pz+dz
                            lx, lz = xx-x0, zz-z0
                            if 0 <= lx < CS and 0 <= lz < CS and 6 < yy < H-8:
                                if out[lx, yy, lz] in (STONE, DIRT):
                                    out[lx, yy, lz] = AIR

    # Wider underground chambers connect the winding passages into discoverable caves.
    for ci in range((x0-4)//32, (x0+CS+3)//32+1):
        for cj in range((z0-4)//32, (z0+CS+3)//32+1):
            code = _bits(ci, cj, s+0x6C31)
            cx, cz = ci*32+16, cj*32+16
            cy = 18 + ((code >> 8) % 42)
            radius = 3 + ((code >> 19) % 3)
            for dx in range(-radius, radius+1):
                for dy in range(-radius, radius+1):
                    for dz in range(-radius, radius+1):
                        if dx*dx + dy*dy + dz*dz > radius*radius:
                            continue
                        lx, lz, yy = cx+dx-x0, cz+dz-z0, cy+dy
                        if 0 <= lx < CS and 0 <= lz < CS and 6 < yy < H-8:
                            if out[lx, yy, lz] in (STONE, DIRT):
                                out[lx, yy, lz] = AIR

    if surface_caves:
        _carve_surface_caves(out, surf, x0, z0, s)

    # Jittered root cells; apply overlapping stamps in absolute cell order.
    for i in range((x0-4)//7,(x0+CS+3)//7+1):
        for j in range((z0-4)//7,(z0+CS+3)//7+1):
            h = _bits(i,j,s+102)
            x,z = i*7+(h&7)%5+1,j*7+((h>>3)&7)%5+1
            if not (x0-4<=x<x0+CS+4 and z0-4<=z<z0+CS+4) or (x-8)**2+(z-8)**2<144:
                continue
            b,y,_,path = _column(x,z,s)
            chance = (0.16+0.78*_noise(x,z,27,s+111),0.67,0.57,0.35)[b]
            if (h>>16)/65536<chance and y>=SEA_LEVEL and not (b==0 and path):
                _stamp(put,x,z,y,b,_bits(i,j,s+104))
    return out


def generate_flat(cx: int, cz: int, SEED: int = SEED) -> np.ndarray:
    """Классический плоский мир: камень, три слоя земли и ровная трава."""
    out = np.zeros((CS, H, CS), dtype=np.uint8)
    out[:, 0, :] = STONE
    out[:, 1:4, :] = DIRT
    out[:, 4, :] = GRASS
    return out


# ---------------------------------------------------------------------------
# Генератор «Равнины» (версия 6). Полностью векторизован на numpy: чанк строится
# за ~1–2 мс и почти не держит GIL, поэтому полёт не роняет FPS.
# Пока рельеф здесь, старые миры (версии 1–5) остаются нетронутыми.
# ---------------------------------------------------------------------------
_PLAINS_BASE = 57            # средний уровень равнин (море — SEA_LEVEL = 48)
_PLAIN_REPLACEABLE = (AIR, TUFT, FERN, REED, DRY_GRASS, POPPY, DAISY)


def _smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _plains_fields(xs, zs, s):
    """Возвращает (высота int32, вес пустыни float) для массивов координат xs, zs."""
    xs = np.asarray(xs, np.float64)
    zs = np.asarray(zs, np.float64)
    broad = _fbm(xs * 0.0045, zs * 0.0045, 3, s + 11)             # крупные «материки» рельефа
    fine = _fbm(xs * 0.03 + 91.0, zs * 0.03 - 47.0, 2, s + 12)    # лёгкая рябь
    hills = _smooth(0.62, 0.86, _fbm(xs * 0.006 - 13.0, zs * 0.006 + 71.0, 3, s + 13))
    lakes = _smooth(0.40, 0.27, _fbm(xs * 0.0085 + 5.0, zs * 0.0085 - 29.0, 3, s + 14))
    near_spawn = _smooth(40.0, 90.0, np.hypot(xs - 8.0, zs - 8.0))   # у спавна воды и холмов нет
    h = (_PLAINS_BASE + (broad - 0.5) * 7.0 + (fine - 0.5) * 2.4
         + hills * near_spawn * 11.0 - lakes * near_spawn * 15.0)
    desert = _smooth(0.60, 0.72, _fbm(xs * 0.0042 + 301.0, zs * 0.0042 + 17.0, 2, s + 15))
    return np.clip(np.floor(h), 3, H - 24).astype(np.int32), desert


def _plains_path(xs, zs, s):
    """Извилистые тропинки: линии уровня двух низкочастотных шумов (ширина ~2–3 блока)."""
    xs = np.asarray(xs, np.float64); zs = np.asarray(zs, np.float64)
    def line(sc, ox, oz, seed, half):
        n = _fbm(xs * sc + ox, zs * sc + oz, 2, seed)
        gx = _fbm((xs + 1.0) * sc + ox, zs * sc + oz, 2, seed) - n
        gz = _fbm(xs * sc + ox, (zs + 1.0) * sc + oz, 2, seed) - n
        grad = np.maximum(np.hypot(gx, gz), 1e-4)
        return np.abs(n - 0.5) < grad * half        # постоянная ширина независимо от крутизны шума
    return line(0.011, 0.0, 0.0, s + 61, 1.3) | line(0.007, 50.0, -20.0, s + 62, 1.1)


def _plains_height_at(x, z, s):
    return int(_plains_fields(np.array([x]), np.array([z]), s)[0][0])


@lru_cache(maxsize=2048)
def _plains_worm(ci, cj, s):
    return _make_worm(ci, cj, s, _plains_height_at)


def plains_biome_weights(x, z, seed=SEED):
    """Совместимо с biome_weights(): (луг, снег, болото, пустыня)."""
    _, d = _plains_fields(np.array([float(x)]), np.array([float(z)]), int(seed) & _MASK)
    d = float(d[0])
    return (1.0 - d, 0.0, 0.0, d)


def plains_biome_at(x, z, seed=SEED):
    w = plains_biome_weights(x, z, seed)
    return 3 if w[3] > w[0] else 0


def generate_plains(cx: int, cz: int, SEED: int = SEED) -> np.ndarray:
    s = int(SEED) & _MASK
    x0, z0 = int(cx) * CS, int(cz) * CS
    ar = np.arange(CS)
    wx = np.broadcast_to((x0 + ar)[:, None], (CS, CS))
    wz = np.broadcast_to((z0 + ar)[None, :], (CS, CS))
    h, dw = _plains_fields(wx, wz, s)
    # пустыня резко не обрывается: граница тоже «дрожит» шумом
    desert = dw > (0.35 + 0.3 * _hash(wx.astype(np.int64) >> 2, wz.astype(np.int64) >> 2, s + 5))
    sandy = (h <= SEA_LEVEL + 1) | desert
    path = _plains_path(wx, wz, s) & ~sandy & (h >= SEA_LEVEL)          # тропинки

    y = np.arange(H, dtype=np.int32)[None, :, None]
    hh = h[:, None, :]
    sd = sandy[:, None, :]
    out = np.where(y <= hh - 4, STONE, 0)
    out = np.where((y > hh - 4) & (y < hh), np.where(sd, SAND, DIRT), out)
    out = np.where(y == hh, np.where(sd, SAND, np.where(path[:, None, :], DIRT, GRASS)), out)
    out = np.where((y > hh) & (y <= SEA_LEVEL), WATER, out)
    out = np.ascontiguousarray(out.astype(np.uint8))
    out[:, 0, :] = STONE

    # трава и цветы (векторно); у самого спавна оставляем чисто
    n = (_hash(wx.astype(np.int64), wz.astype(np.int64), s + 93) * 100.0).astype(np.int32)
    land = (h >= SEA_LEVEL) & (h < H - 30)
    clear = ((wx - 8) ** 2 + (wz - 8) ** 2) >= 9
    meadow = land & clear & ~sandy & ~path
    plant = np.zeros((CS, CS), np.uint8)
    plant[meadow & (n < 30)] = TUFT
    plant[meadow & (n < 9)] = FERN
    plant[meadow & (n < 3)] = DAISY
    plant[meadow & (n == 0)] = POPPY
    plant[land & clear & desert & (n < 4)] = DRY_GRASS
    plant[land & clear & ~desert & (h <= SEA_LEVEL + 1) & (h >= SEA_LEVEL - 1) & (n > 93)] = REED
    ii, jj = np.nonzero(plant)
    out[ii, h[ii, jj] + 1, jj] = plant[ii, jj]

    # пещеры: входы на поверхности и подземные залы (numpy, без циклов по вокселям)
    _carve_surface_caves(out, h, x0, z0, s, _plains_worm)
    _carve_chambers(out, x0, z0, s)

    # деревья и кактусы: корневые ячейки 9x9 со смещением, крона не больше 4 блоков
    cells_i = np.arange((x0 - 4) // 6, (x0 + CS + 3) // 6 + 1)
    cells_j = np.arange((z0 - 4) // 6, (z0 + CS + 3) // 6 + 1)
    ci, cj = np.meshgrid(cells_i, cells_j, indexing="ij")
    ci, cj = ci.ravel().astype(np.int64), cj.ravel().astype(np.int64)
    hc = np.array([_bits(int(a), int(b), s + 102) for a, b in zip(ci, cj)], np.int64)
    tx = ci * 6 + (hc & 7) % 5 + 1
    tz = cj * 6 + ((hc >> 3) & 7) % 5 + 1
    inside = (tx >= x0 - 4) & (tx < x0 + CS + 4) & (tz >= z0 - 4) & (tz < z0 + CS + 4)
    inside &= ((tx - 8) ** 2 + (tz - 8) ** 2) >= 144
    if inside.any():
        ci, cj, hc, tx, tz = ci[inside], cj[inside], hc[inside], tx[inside], tz[inside]
        ty, tdw = _plains_fields(tx, tz, s)
        grove = _noise_vec(tx, tz, 90.0, s + 111)               # рощи: деревья растут кучнее
        for k in range(len(tx)):
            x, z, y0 = int(tx[k]), int(tz[k]), int(ty[k])
            if y0 < SEA_LEVEL + 1 or _plains_path(np.array([x]), np.array([z]), s)[0]:
                continue
            is_desert = tdw[k] > 0.5
            chance = 0.18 + 0.7 * max(0.0, float(grove[k]) - 0.42) if not is_desert else 0.06
            if (int(hc[k]) >> 16) / 65536.0 < chance:
                _stamp(_plains_put(out, x0, z0), x, z, y0, 3 if is_desert else 0, _bits(int(ci[k]), int(cj[k]), s + 104))
    return out


def _noise_vec(x, z, scale, s):
    return _vnoise(np.asarray(x, np.float64) / scale, np.asarray(z, np.float64) / scale, s)


def _plains_put(out, x0, z0):
    def put(x, y, z, block, leaf):
        i, j = x - x0, z - z0
        if 0 <= i < CS and 0 <= j < CS and 0 <= y < H and (not leaf or out[i, y, j] in _PLAIN_REPLACEABLE):
            out[i, y, j] = block
    return put


def _carve_chambers(out, x0, z0, s):
    """Подземные залы-сферы: по одной на ячейку 32x32, вырезаются векторно."""
    for ci in range((x0 - 8) // 32, (x0 + CS + 7) // 32 + 1):
        for cj in range((z0 - 8) // 32, (z0 + CS + 7) // 32 + 1):
            code = _bits(ci, cj, s + 0x6C31)
            if code & 3 == 0:
                continue
            cxx, czz = ci * 32 + 4 + ((code >> 4) & 15), cj * 32 + 4 + ((code >> 9) & 15)
            cy = 16 + ((code >> 8) % 30)
            r = 3 + ((code >> 19) % 3)
            ix0, ix1 = max(0, cxx - r - x0), min(CS, cxx + r + 1 - x0)
            iz0, iz1 = max(0, czz - r - z0), min(CS, czz + r + 1 - z0)
            if ix0 >= ix1 or iz0 >= iz1:
                continue
            iy0, iy1 = cy - r, cy + r + 1
            gx = (np.arange(ix0, ix1) + x0 - cxx)[:, None, None]
            gy = (np.arange(iy0, iy1) - cy)[None, :, None]
            gz = (np.arange(iz0, iz1) + z0 - czz)[None, None, :]
            mask = gx * gx + gy * gy + gz * gz <= r * r
            region = out[ix0:ix1, iy0:iy1, iz0:iz1]
            mask &= (region == STONE) | (region == DIRT)
            region[mask] = AIR
