import math

import numpy as np

from .blocks import (
    SOLID, WATER, LAVA, BED, BED_HEAD, DOOR, DOOR_TOP,
    DOOR_OPEN, DOOR_TOP_OPEN, DOOR_X, DOOR_TOP_X,
    DOOR_OPEN_X, DOOR_TOP_OPEN_X,
)
from .config import EYE, PLAYER_W, PLAYER_H


class Player:
    def __init__(self, world):
        self.world = world
        sx, sz = 8, 8
        self.pos = np.array([sx + 0.5, world.surface_y(sx, sz) + 1.0, sz + 0.5])
        self.spawn_pos = self.pos.copy()
        self.vel = np.zeros(3)
        self.yaw = math.radians(-35)
        self.pitch = math.radians(-12)
        self.fly = False
        self.on_ground = False
        self.speed_mul = 1.0
        self.walk_phase = 0.0
        self.walk_bob = 0.0
        self.sneak_blend = 0.0
        self.sneaking = False
        self.sprint_blend = 0.0
        self.max_health = 20.0
        self.health = self.max_health

    def respawn(self):
        self.pos = self.spawn_pos.copy()
        self.vel[:] = 0

    # --- камера
    def forward_vec(self):
        cp = math.cos(self.pitch)
        return np.array([math.sin(self.yaw) * cp, math.sin(self.pitch), -math.cos(self.yaw) * cp])

    def right_up(self):
        f = self.forward_vec()
        r = np.array([math.cos(self.yaw), 0.0, math.sin(self.yaw)])
        return r, np.cross(r, f)

    @property
    def height(self):
        return PLAYER_H - 0.30 * self.sneak_blend

    def eye(self):
        return self.pos + np.array([0.0, EYE - 0.34 * self.sneak_blend + self.walk_bob, 0.0])

    def view_proj(self, aspect, fov_deg=75.0):
        f = self.forward_vec()
        r, u = self.right_up()
        V = np.eye(4)
        V[0, :3], V[1, :3], V[2, :3] = r, u, -f
        n, fa = 0.08, 600.0
        t = 1.0 / math.tan(math.radians(fov_deg) / 2)
        P = np.zeros((4, 4))
        P[0, 0], P[1, 1] = t / aspect, t
        P[2, 2], P[2, 3] = (fa + n) / (n - fa), 2 * fa * n / (n - fa)
        P[3, 2] = -1.0
        return P @ V

    # --- физика
    def collides(self, p):
        x0, x1 = math.floor(p[0] - PLAYER_W), math.floor(p[0] + PLAYER_W - 1e-6)
        y0, y1 = math.floor(p[1]), math.floor(p[1] + self.height - 1e-6)
        z0, z1 = math.floor(p[2] - PLAYER_W), math.floor(p[2] + PLAYER_W - 1e-6)
        gb = self.world.get_block
        px0, px1 = p[0] - PLAYER_W, p[0] + PLAYER_W
        py0, py1 = p[1], p[1] + self.height
        pz0, pz1 = p[2] - PLAYER_W, p[2] + PLAYER_W
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                for z in range(z0, z1 + 1):
                    block = gb(x, y, z)
                    if block in (BED, BED_HEAD):
                        # Beds are low furniture, not full opaque cubes.
                        if (px0 < x + 0.98 and px1 > x + 0.02 and
                                py0 < y + 0.55 and py1 > y and
                                pz0 < z + 0.98 and pz1 > z + 0.02):
                            return True
                    elif block in (DOOR, DOOR_TOP):
                        # This door orientation is a thin panel in the X/Y plane.
                        if (px0 < x + 0.98 and px1 > x + 0.02 and
                                py0 < y + 1.0 and py1 > y and
                                pz0 < z + 0.20 and pz1 > z + 0.04):
                            return True
                    elif block in (DOOR_X, DOOR_TOP_X):
                        # Rotated door panel: thin in X, spanning the Z/Y plane.
                        if (px0 < x + 0.20 and px1 > x + 0.04 and
                                py0 < y + 1.0 and py1 > y and
                                pz0 < z + 0.98 and pz1 > z + 0.02):
                            return True
                    elif SOLID[block]:
                        return True
        return False

    def move_axis(self, axis, delta):
        if delta == 0.0:
            return False
        self.pos[axis] += delta
        if not self.collides(self.pos):
            return False
        p = self.pos[axis]
        if axis == 1:
            height = self.height
            self.pos[1] = (math.floor(p + height) - height - 1e-4) if delta > 0 else (math.floor(p) + 1 + 1e-4)
        else:
            self.pos[axis] = (math.floor(p + PLAYER_W) - PLAYER_W - 1e-4) if delta > 0 \
                else (math.floor(p - PLAYER_W) + 1 + PLAYER_W + 1e-4)
        self.vel[axis] = 0.0
        return True

    def overlaps(self, x, y, z):
        p = self.pos
        return (p[0] - PLAYER_W < x + 1 and p[0] + PLAYER_W > x and
                p[1] < y + 1 and p[1] + self.height > y and
                p[2] - PLAYER_W < z + 1 and p[2] + PLAYER_W > z)

    def physics_step(self, dt, inp):
        """inp: dict(fwd, strafe в -1..1; jump, sprint, sneak — bool)."""
        sy, cy = math.sin(self.yaw), math.cos(self.yaw)
        fwd, strafe = inp["fwd"], inp["strafe"]
        wx, wz = sy * fwd + cy * strafe, -cy * fwd + sy * strafe
        ln = math.hypot(wx, wz)
        if ln > 0:
            wx, wz = wx / ln, wz / ln
        ctrl, shift, space = inp["sprint"], inp["sneak"], inp["jump"]
        self.sneaking = bool(shift and not self.fly)
        target_crouch = 1.0 if self.sneaking else 0.0
        self.sneak_blend += (target_crouch - self.sneak_blend) * min(1.0, dt * 12.0)
        k = self.speed_mul

        if self.fly:
            sp = 11.0 * (2.5 if ctrl else 1.0) * k
            up = int(space) - int(shift)
            tgt = np.array([wx * sp, up * sp * 0.8, wz * sp])
            self.vel += (tgt - self.vel) * min(1.0, 9.0 * dt)
        else:
            gb = self.world.get_block
            px, pz = math.floor(self.pos[0]), math.floor(self.pos[2])
            # Detect water across the body, not only at its midpoint. Otherwise the
            # swim state stops while the player's lower half is still submerged.
            water_levels = (0.10, self.height * 0.50, max(0.10, self.height - 0.10))
            in_water = any(gb(px, math.floor(self.pos[1] + off), pz) == WATER for off in water_levels)
            sp = 4.4 * (1.55 if ctrl and not shift else 1.0) * (0.5 if in_water else 1.0) *                  (0.32 if self.sneaking else 1.0) * k
            a = min(1.0, (14.0 if self.on_ground else (6.0 if in_water else 5.0)) * dt)
            self.vel[0] += (wx * sp - self.vel[0]) * a
            self.vel[2] += (wz * sp - self.vel[2]) * a
            if in_water:
                # Buoyancy + strong jump impulse lets the player swim out of deep water.
                self.vel[1] += -2.8 * dt
                self.vel[1] *= max(0.0, 1.0 - 1.8 * dt)
                if space:
                    self.vel[1] = max(self.vel[1], 6.0)
                self.vel[1] = max(-4.0, min(6.0, self.vel[1]))
            else:
                self.vel[1] -= 28.0 * dt
                if space and self.on_ground:
                    self.vel[1] = 8.6
            self.vel[1] = max(self.vel[1], -50.0)

        moving = (abs(fwd) + abs(strafe)) > 0.05 and (self.on_ground or self.fly)
        sprinting = bool(ctrl and not shift and moving and not self.fly)
        self.sprint_blend += ((1.0 if sprinting else 0.0) - self.sprint_blend) * min(1.0, dt * 7.0)
        if moving:
            self.walk_phase += dt * (13.0 if ctrl else 9.0)
            target_bob = math.sin(self.walk_phase * 2.0) * (0.020 if self.sneaking else 0.045)
        else:
            target_bob = 0.0
        self.walk_bob += (target_bob - self.walk_bob) * min(1.0, dt * 12.0)

        d = self.vel * dt
        self.on_ground = False
        if self.move_axis(1, d[1]) and d[1] < 0:
            self.on_ground = True
        self.move_axis(0, d[0])
        self.move_axis(2, d[2])
