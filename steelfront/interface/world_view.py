import math
import random

import pygame

from steelfront.interface.theme import BLUE, RED
from steelfront.vehicles.sprites import body_sprite, turret_sprite

THEMES = {
    'winter_field': {'ground': (168, 176, 160), 'patch': (150, 160, 142), 'detail': (188, 196, 178)},
    'summer_village': {'ground': (128, 142, 96), 'patch': (114, 128, 86), 'detail': (146, 158, 112)},
    'modern_city': {'ground': (110, 112, 108), 'patch': (100, 102, 98), 'detail': (124, 126, 122)},
    'desert_range': {'ground': (176, 156, 112), 'patch': (162, 142, 100), 'detail': (188, 168, 124)},
}

OBSTACLE_COLORS = {
    'building': ((96, 92, 86), (70, 67, 62)),
    'ruin': ((110, 104, 94), (78, 74, 66)),
    'rock': ((120, 118, 112), (92, 90, 85)),
    'tree': ((52, 84, 48), (38, 62, 36)),
    'bunker': ((86, 90, 82), (60, 63, 57)),
    'wall': ((100, 100, 94), (74, 74, 70)),
    'trench': ((58, 54, 48), (44, 41, 37)),
    'road': ((78, 76, 72), (60, 58, 54)),
    'water': ((52, 84, 116), (36, 60, 88)),
    'mud': ((96, 82, 62), (74, 63, 48)),
}

_tile_cache = {}


def ground_tile(theme):
    if theme in _tile_cache:
        return _tile_cache[theme]
    palette = THEMES.get(theme, THEMES['winter_field'])
    tile = pygame.Surface((256, 256))
    tile.fill(palette['ground'])
    rng = random.Random(hash(theme) & 0xffff)
    for _ in range(70):
        x, y = rng.randrange(256), rng.randrange(256)
        w, h = rng.randrange(8, 40), rng.randrange(6, 28)
        color = palette['patch'] if rng.random() < 0.5 else palette['detail']
        pygame.draw.ellipse(tile, color, (x, y, w, h))
    _tile_cache[theme] = tile
    return tile


def draw_ground(surface, map_data, camera):
    palette = THEMES.get(map_data.theme, THEMES['winter_field'])
    surface.fill(palette['ground'])
    tile = ground_tile(map_data.theme)
    ox, oy = camera
    tw = tile.get_width()
    start_x = -int(ox % tw) - tw
    start_y = -int(oy % tw) - tw
    for x in range(start_x, surface.get_width() + tw, tw):
        for y in range(start_y, surface.get_height() + tw, tw):
            surface.blit(tile, (x, y))
    pygame.draw.rect(surface, (40, 42, 38), (-ox, -oy, map_data.width, map_data.height), 6)


def draw_obstacles(surface, map_data, camera):
    ox, oy = camera
    view = pygame.Rect(-ox - 50, -oy - 50, surface.get_width() + 100, surface.get_height() + 100)
    for obstacle in map_data.raw_obstacles:
        rect = pygame.Rect(obstacle['x'] - ox, obstacle['y'] - oy, obstacle['w'], obstacle['h'])
        if not view.colliderect(rect):
            continue
        kind = obstacle['type']
        base, dark = OBSTACLE_COLORS.get(kind, ((100, 100, 100), (70, 70, 70)))
        if kind == 'tree':
            pygame.draw.circle(surface, dark, rect.center, rect.w // 2 + 3)
            pygame.draw.circle(surface, base, rect.center, rect.w // 2)
            pygame.draw.circle(surface, (30, 50, 28), rect.center, 3)
        elif kind == 'rock':
            pygame.draw.ellipse(surface, dark, rect.inflate(6, 6))
            pygame.draw.ellipse(surface, base, rect)
        elif kind == 'trench':
            pygame.draw.rect(surface, base, rect, border_radius=6)
            pygame.draw.rect(surface, dark, rect, 3, border_radius=6)
        elif kind == 'road':
            pygame.draw.rect(surface, base, rect)
            pygame.draw.rect(surface, dark, rect, 2)
            if rect.w >= rect.h and rect.h >= 12:
                dash_w = 26
                for dx in range(6, rect.w - dash_w, dash_w * 2):
                    pygame.draw.line(surface, (170, 165, 150),
                                     (rect.x + dx, rect.centery), (rect.x + dx + dash_w, rect.centery), 2)
            elif rect.h > rect.w and rect.w >= 12:
                dash_h = 26
                for dy in range(6, rect.h - dash_h, dash_h * 2):
                    pygame.draw.line(surface, (170, 165, 150),
                                     (rect.centerx, rect.y + dy), (rect.centerx, rect.y + dy + dash_h), 2)
        elif kind == 'water':
            pygame.draw.ellipse(surface, dark, rect)
            pygame.draw.ellipse(surface, base, rect.inflate(-8, -8))
            for i in range(3):
                t = 0.25 + i * 0.25
                wy = int(rect.y + rect.h * t)
                wave = pygame.Surface((int(rect.w * 0.5), 3), pygame.SRCALPHA)
                pygame.draw.line(wave, (150, 190, 210, 120), (0, 1), (wave.get_width(), 1), 2)
                surface.blit(wave, (int(rect.x + rect.w * (0.2 + 0.06 * i)), wy))
        elif kind == 'wall':
            pygame.draw.rect(surface, base, rect)
            pygame.draw.rect(surface, dark, rect, 2)
        elif kind == 'bunker':
            pygame.draw.rect(surface, base, rect, border_radius=8)
            pygame.draw.rect(surface, dark, rect, 4, border_radius=8)
            pygame.draw.line(surface, dark, (rect.x + 6, rect.centery), (rect.right - 6, rect.centery), 2)
        elif kind == 'ruin':
            pygame.draw.rect(surface, base, rect, border_radius=4)
            pygame.draw.rect(surface, dark, rect, 3, border_radius=4)
            rng = random.Random(hash((rect.x, rect.y)) & 0xffff)
            for _ in range(5):
                bx = rect.x + rng.randrange(max(1, rect.w - 12))
                by = rect.y + rng.randrange(max(1, rect.h - 12))
                pygame.draw.rect(surface, dark, (bx, by, 10, 4))
        else:
            pygame.draw.rect(surface, base, rect, border_radius=3)
            pygame.draw.rect(surface, dark, rect, 3, border_radius=3)
            inset = rect.inflate(-8, -8)
            if inset.w > 4 and inset.h > 4:
                pygame.draw.rect(surface, dark, inset, 1, border_radius=2)


def _rot(surface, angle):
    return pygame.transform.rotate(surface, -math.degrees(angle))


def draw_tank(surface, state, spec, colors, camera, marker=None):
    ox, oy = camera
    body = body_sprite(spec, colors)
    turret = turret_sprite(spec, colors)
    hull_angle = state.get('hull', 0.0)
    turret_angle = state.get('turret', 0.0)
    x = state['x'] - ox
    y = state['y'] - oy
    dead = state.get('dead', False)
    body_rot = _rot(body, hull_angle)
    turret_rot = _rot(turret, turret_angle)
    if dead:
        body_rot = body_rot.copy()
        body_rot.fill((30, 30, 30), special_flags=pygame.BLEND_MULT)
        turret_rot = turret_rot.copy()
        turret_rot.fill((30, 30, 30), special_flags=pygame.BLEND_MULT)
    surface.blit(body_rot, body_rot.get_rect(center=(x, y)))
    if not dead:
        surface.blit(turret_rot, turret_rot.get_rect(center=(x, y)))
        if marker:
            pygame.draw.circle(surface, marker, (int(x), int(y) - spec.radius - 8), 4)
    hp_ratio = state.get('hp', 1) / max(1, state.get('max_hp', 1))
    if not dead and hp_ratio < 1.0:
        bar_w = spec.radius * 1.8
        bar = pygame.Rect(0, 0, bar_w, 4)
        bar.center = (int(x), int(y) + spec.radius + 6)
        pygame.draw.rect(surface, (20, 20, 20), bar.inflate(2, 2))
        pygame.draw.rect(surface, (196, 60, 50) if hp_ratio < 0.35 else (120, 190, 90),
                         (bar.x, bar.y, int(bar_w * hp_ratio), bar.h))


def draw_shells(surface, shells, camera):
    ox, oy = camera
    for shell in shells:
        x = shell['x'] - ox
        y = shell['y'] - oy
        color = tuple(shell.get('color', (240, 240, 180)))
        pygame.draw.line(surface, color,
                         (x - math.cos(shell['angle']) * 10, y - math.sin(shell['angle']) * 10),
                         (x, y), 3)


def draw_wrecks(surface, wrecks, catalog, factions, camera):
    ox, oy = camera
    for wreck in wrecks:
        spec = catalog.get(wreck.get('vehicle'))
        if spec is None:
            continue
        colors = factions.get(spec.faction, {}).get('colors', {'hull': (60, 60, 60)})
        state = {'x': wreck['x'], 'y': wreck['y'], 'hull': wreck.get('hull', 0.0), 'dead': True}
        draw_tank(surface, state, spec, colors, camera)


def draw_range_indicator(surface, player_state, mouse_world, camera, max_range=900):
    ox, oy = camera
    x = player_state['x'] - ox
    y = player_state['y'] - oy
    dist = math.hypot(mouse_world[0] - player_state['x'], mouse_world[1] - player_state['y'])
    color = (210, 200, 120) if dist <= max_range else (200, 90, 70)
    pygame.draw.circle(surface, color, (int(mouse_world[0] - ox), int(mouse_world[1] - oy)), 7, 2)
    pygame.draw.line(surface, color, (int(x), int(y)),
                     (int(mouse_world[0] - ox), int(mouse_world[1] - oy)), 1)
