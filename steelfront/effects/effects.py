import math
import random

import pygame


class Effect:
    __slots__ = ('kind', 'x', 'y', 'angle', 'age', 'ttl', 'data')

    def __init__(self, kind, x, y, angle=0.0, ttl=0.5, data=None):
        self.kind = kind
        self.x = x
        self.y = y
        self.angle = angle
        self.age = 0.0
        self.ttl = ttl
        self.data = data or {}


class EffectManager:
    def __init__(self):
        self.effects = []
        self.smoke = []

    def clear(self):
        self.effects.clear()
        self.smoke.clear()

    def add(self, kind, x, y, angle=0.0, ttl=0.5, data=None):
        self.effects.append(Effect(kind, x, y, angle, ttl, data))
        if kind == 'explosion':
            for _ in range(14):
                ang = random.uniform(0, 2 * math.pi)
                self.smoke.append({'x': x, 'y': y, 'vx': math.cos(ang) * random.uniform(20, 90),
                                   'vy': math.sin(ang) * random.uniform(20, 90), 'age': 0.0,
                                   'ttl': random.uniform(0.8, 1.8), 'r': random.uniform(6, 16)})

    def add_message(self, msg):
        kind = msg.get('kind')
        if not kind:
            return
        x = float(msg.get('x', 0))
        y = float(msg.get('y', 0))
        angle = float(msg.get('angle', 0))
        if kind == 'muzzle':
            self.add('muzzle', x, y, angle, 0.12)
        elif kind == 'tracer':
            self.add('tracer', x, y, angle, 0.35, {'x2': float(msg.get('x2', x)), 'y2': float(msg.get('y2', y)),
                                                   'color': tuple(msg.get('color', (240, 240, 180)))})
        elif kind == 'penetration':
            self.add('penetration', x, y, angle, 0.5)
        elif kind == 'ricochet':
            self.add('ricochet', x, y, angle, 0.4)
        elif kind == 'blocked':
            self.add('blocked', x, y, angle, 0.35)
        elif kind == 'explosion':
            self.add('explosion', x, y, angle, 0.7, {'r': float(msg.get('r', 60))})

    def update(self, dt):
        alive = []
        for fx in self.effects:
            fx.age += dt
            if fx.age < fx.ttl:
                alive.append(fx)
        self.effects = alive
        alive_smoke = []
        for p in self.smoke:
            p['age'] += dt
            p['x'] += p['vx'] * dt
            p['y'] += p['vy'] * dt
            p['vx'] *= 0.94
            p['vy'] *= 0.94
            if p['age'] < p['ttl']:
                alive_smoke.append(p)
        self.smoke = alive_smoke

    def _spark(self, surface, fx, color, count, spread):
        t = fx.age / fx.ttl
        for i in range(count):
            ang = fx.angle + math.pi + random.uniform(-spread, spread)
            dist = 14 * t * (1 + i % 3)
            x = fx.x + math.cos(ang) * dist
            y = fx.y + math.sin(ang) * dist
            pygame.draw.circle(surface, color, (int(x), int(y)), max(1, int(3 * (1 - t))))

    def draw(self, surface, camera):
        ox, oy = camera[0], camera[1]
        for p in self.smoke:
            t = p['age'] / p['ttl']
            alpha = max(0, int(150 * (1 - t)))
            r = int(p['r'] * (0.6 + t * 1.4))
            part = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
            pygame.draw.circle(part, (70, 70, 70, alpha), (r, r), r)
            surface.blit(part, (p['x'] - ox - r, p['y'] - oy - r))
        for fx in self.effects:
            t = fx.age / fx.ttl
            x = fx.x - ox
            y = fx.y - oy
            if fx.kind == 'muzzle':
                r = int(18 * (1 - t) + 4)
                flash = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
                pygame.draw.circle(flash, (255, 240, 170, int(220 * (1 - t))), (r, r), r)
                pygame.draw.circle(flash, (255, 255, 255, int(200 * (1 - t))), (r, r), max(1, r // 2))
                surface.blit(flash, (x - r, y - r))
                for i in range(4):
                    ang = fx.angle + math.pi / 2 * i
                    ex = x + math.cos(ang) * r * 1.4
                    ey = y + math.sin(ang) * r * 1.4
                    pygame.draw.line(surface, (255, 210, 120, int(200 * (1 - t))), (x, y), (ex, ey), 2)
            elif fx.kind == 'tracer':
                x2 = fx.data['x2'] - ox
                y2 = fx.data['y2'] - oy
                pygame.draw.line(surface, fx.data['color'], (x, y), (x2, y2), 2)
            elif fx.kind == 'penetration':
                self._spark(surface, fx, (255, 120, 60), 10, 0.7)
                pygame.draw.circle(surface, (255, 200, 120), (int(x), int(y)), int(6 * (1 - t)) + 1)
            elif fx.kind == 'ricochet':
                self._spark(surface, fx, (230, 230, 255), 8, 0.5)
                pygame.draw.circle(surface, (240, 240, 255), (int(x), int(y)), int(4 * (1 - t)) + 1)
            elif fx.kind == 'blocked':
                self._spark(surface, fx, (180, 180, 180), 6, 0.4)
            elif fx.kind == 'dust':
                r = int(8 + 14 * t)
                part = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
                pygame.draw.circle(part, (120, 108, 88, int(90 * (1 - t))), (r, r), r)
                surface.blit(part, (x - r, y - r))
            elif fx.kind == 'explosion':
                r = int(fx.data.get('r', 60) * (0.4 + t))
                exp = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
                color = (255, int(140 + 80 * (1 - t)), 60, int(200 * (1 - t)))
                pygame.draw.circle(exp, color, (r, r), r)
                pygame.draw.circle(exp, (255, 240, 200, int(160 * (1 - t))), (r, r), max(1, int(r * 0.5)))
                surface.blit(exp, (x - r, y - r))
