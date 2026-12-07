import math
import time

from steelfront.util import clamp


class Shell:
    __slots__ = ('x', 'y', 'angle', 'speed', 'penetration', 'damage', 'ammo', 'owner', 'age', 'splash', 'rico_angle', 'turret_hit')

    def __init__(self, x, y, angle, speed, penetration, damage, ammo, owner, splash=0.0, rico_angle=70.0):
        self.x = x
        self.y = y
        self.angle = angle
        self.speed = speed
        self.penetration = penetration
        self.damage = damage
        self.ammo = ammo
        self.owner = owner
        self.age = 0.0
        self.splash = splash
        self.rico_angle = rico_angle
        self.turret_hit = False


class Tank:
    def __init__(self, pid, name, spec, x, y, team, ammo_types):
        self.id = pid
        self.name = name
        self.spec = spec
        self.x = float(x)
        self.y = float(y)
        self.hull_angle = 0.0
        self.turret_angle = 0.0
        self.vel = 0.0
        self.hp = spec.hp
        self.max_hp = spec.hp
        self.dead = False
        self.team = team
        self.kills = 0
        self.deaths = 0
        self.last_shot = 0.0
        self.reload_until = 0.0
        self.ammo_types = ammo_types
        self.ammo_index = 0
        self.ammo_counts = {a.id: self._default_ammo(a.id) for a in ammo_types}
        self.respawn_at = 0.0
        self.invuln_until = 0.0
        self.controls = {'throttle': 0.0, 'steer': 0.0, 'turret': None, 'fire': False, 'ammo': 0}
        self.track_anim = 0.0
        self.fired_this_tick = False

    def _default_ammo(self, ammo_id):
        auto = bool(self.spec.gun.get('auto'))
        return 120 if auto else 28

    @property
    def current_ammo(self):
        if not self.ammo_types:
            return None
        idx = clamp(self.ammo_index, 0, len(self.ammo_types) - 1)
        return self.ammo_types[idx]

    @property
    def radius(self):
        return self.spec.radius

    def set_controls(self, msg, now):
        self.controls['throttle'] = clamp(float(msg.get('throttle', 0.0)), -1.0, 1.0)
        self.controls['steer'] = clamp(float(msg.get('steer', 0.0)), -1.0, 1.0)
        turret = msg.get('turret')
        if isinstance(turret, (int, float)) and math.isfinite(turret):
            self.controls['turret'] = float(turret) % (2 * math.pi)
        self.controls['fire'] = bool(msg.get('fire', False))
        ammo_idx = msg.get('ammo')
        if isinstance(ammo_idx, int) and 0 <= ammo_idx < len(self.ammo_types):
            self.ammo_index = ammo_idx

    def update_physics(self, dt, map_rects, now, terrain=1.0):
        if self.dead:
            return
        spec = self.spec
        throttle = self.controls['throttle']
        steer = self.controls['steer']
        target_speed = throttle * (spec.max_speed if throttle >= 0 else spec.reverse_speed) * terrain
        accel = spec.accel * terrain if abs(target_speed) > abs(self.vel) else spec.accel * 1.6
        if target_speed > self.vel:
            self.vel = min(target_speed, self.vel + accel * dt)
        elif target_speed < self.vel:
            self.vel = max(target_speed, self.vel - accel * dt)
        else:
            self.vel = target_speed
        speed_factor = 0.55 + 0.45 * min(1.0, abs(self.vel) / max(1.0, spec.max_speed))
        turn_rate = math.radians(spec.hull_turn) * speed_factor
        self.hull_angle = (self.hull_angle + steer * turn_rate * dt) % (2 * math.pi)
        dx = math.cos(self.hull_angle) * self.vel * dt
        dy = math.sin(self.hull_angle) * self.vel * dt
        self.x += dx
        self.y += dy
        self.track_anim += self.vel * dt
        self._collide(map_rects)
        target = self.controls['turret']
        if target is not None:
            spec = self.spec
            rate = math.radians(spec.turret_turn) * dt
            if spec.no_turret:
                self.turret_angle = self.hull_angle
            else:
                diff = (target - self.turret_angle + math.pi) % (2 * math.pi) - math.pi
                if abs(diff) <= rate:
                    self.turret_angle = target
                else:
                    self.turret_angle = (self.turret_angle + math.copysign(rate, diff)) % (2 * math.pi)

    def _collide(self, map_rects):
        r = self.radius
        for rect in map_rects:
            rx, ry, rw, rh = rect
            nx = clamp(self.x, rx, rx + rw)
            ny = clamp(self.y, ry, ry + rh)
            dx = self.x - nx
            dy = self.y - ny
            dist_sq = dx * dx + dy * dy
            if dist_sq >= r * r:
                continue
            if dist_sq > 1e-6:
                dist = math.sqrt(dist_sq)
                push = r - dist
                self.x += dx / dist * push
                self.y += dy / dist * push
            else:
                left = self.x - rx
                right = rx + rw - self.x
                top = self.y - ry
                bottom = ry + rh - self.y
                m = min(left, right, top, bottom)
                if m == left:
                    self.x = rx - r
                elif m == right:
                    self.x = rx + rw + r
                elif m == top:
                    self.y = ry - r
                else:
                    self.y = ry + rh + r
            self.vel *= 0.4

    def muzzle_position(self):
        sp = self.spec.sprite
        gun_len = sp.get('gun_len', 34)
        turret_l = sp.get('turret', {}).get('l', 26)
        dist = turret_l * 0.5 + gun_len - 2
        mx = self.x + math.cos(self.turret_angle) * dist
        my = self.y + math.sin(self.turret_angle) * dist
        return mx, my

    def can_fire(self, now):
        if self.dead or now < self.reload_until:
            return False
        ammo = self.current_ammo
        if ammo is None or self.ammo_counts.get(ammo.id, 0) <= 0:
            return False
        return True

    def fire(self, now, base_shell_speed=620.0):
        if not self.can_fire(now):
            return None
        ammo = self.current_ammo
        self.ammo_counts[ammo.id] = max(0, self.ammo_counts[ammo.id] - 1)
        self.last_shot = now
        self.reload_until = now + float(self.spec.gun.get('reload', 5.0))
        mx, my = self.muzzle_position()
        shell = Shell(
            mx, my, self.turret_angle,
            base_shell_speed * ammo.speed,
            float(self.spec.gun['penetration']) * ammo.penetration,
            float(self.spec.gun['damage']) * ammo.damage,
            ammo, self.id,
            splash=ammo.splash, rico_angle=ammo.ricochet_angle,
        )
        return shell

    def take_damage(self, dmg, now):
        if self.dead or now < self.invuln_until:
            return False
        self.hp -= int(dmg)
        if self.hp <= 0:
            self.hp = 0
            self.dead = True
            self.deaths += 1
            return True
        return False

    def respawn(self, x, y, now):
        self.hp = self.spec.hp
        self.x = x
        self.y = y
        self.dead = False
        self.vel = 0.0
        self.invuln_until = now + 3.0
        self.reload_until = now + 1.0
        self.ammo_counts = {a.id: self._default_ammo(a.id) for a in self.ammo_types}

    def public_state(self):
        return {
            'id': self.id, 'name': self.name, 'vehicle': self.spec.id,
            'x': round(self.x, 1), 'y': round(self.y, 1),
            'hull': round(self.hull_angle, 3), 'turret': round(self.turret_angle, 3),
            'hp': self.hp, 'max_hp': self.spec.hp, 'dead': self.dead,
            'team': self.team, 'kills': self.kills, 'deaths': self.deaths,
            'ammo': self.ammo_index,
        }
