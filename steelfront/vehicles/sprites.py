import math
from pathlib import Path

import pygame

from steelfront.eras.registry import DATA_DIR

ASSET_DIR = Path(__file__).resolve().parents[2] / 'assets' / 'vehicles'
SCALE = 2
_cache = {}


def _asset_path(era, vehicle_id, part):
    return ASSET_DIR / f'{era}_{vehicle_id}_{part}.png'


def _cached(key, factory):
    if key not in _cache:
        _cache[key] = factory()
    return _cache[key]


def _mix(color, other, t):
    return tuple(int(c + (o - c) * t) for c, o in zip(color[:3], other[:3]))


def _shade(color, factor):
    return tuple(max(0, min(255, int(c * factor))) for c in color[:3])


def _track_sprite(length, width, colors, wheels, wheeled):
    w, h = length, width
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    base = colors['dark']
    if wheeled:
        pygame.draw.rect(surf, _shade(base, 0.85), (0, 0, w, h), border_radius=6)
        count = max(3, wheels)
        r = h * 0.34
        for i in range(count):
            cx = r + (w - 2 * r) * i / (count - 1)
            pygame.draw.circle(surf, _shade(base, 1.25), (int(cx), h // 2), int(r))
            pygame.draw.circle(surf, _shade(base, 0.6), (int(cx), h // 2), int(r * 0.45))
        pygame.draw.rect(surf, _shade(base, 1.1), (0, 0, w, h), 2, border_radius=6)
        return surf
    pygame.draw.rect(surf, _shade(base, 0.8), (0, 0, w, h), border_radius=4)
    link = max(4, w // 28)
    for x in range(0, w, link):
        shade = 0.95 + 0.12 * ((x // link) % 2)
        pygame.draw.rect(surf, _shade(base, shade), (x, 1, link - 1, h - 2))
    count = max(4, wheels)
    r = h * 0.30
    for i in range(count):
        cx = r + (w - 2 * r) * i / (count - 1)
        pygame.draw.circle(surf, _shade(base, 1.3), (int(cx), h // 2), int(r))
        pygame.draw.circle(surf, _shade(base, 0.55), (int(cx), h // 2), int(r * 0.4))
    pygame.draw.rect(surf, _shade(base, 1.15), (0, 0, w, h), 2, border_radius=4)
    return surf


def _hull_sprite(spec, colors):
    sp = spec.sprite
    length = int(sp.get('length', 64))
    width = int(sp.get('width', 32))
    hull_w = int(sp.get('hull_w', width * 0.88))
    wheeled = bool(sp.get('wheeled'))
    wheels = int(sp.get('road_wheels', 6))
    hull = colors['hull']
    surf_w = length + 8
    surf = pygame.Surface((surf_w, width), pygame.SRCALPHA)
    cy = width // 2
    track_h = max(6, int(width * 0.18))
    for side in (0, 1):
        ty = 1 if side == 0 else width - track_h - 1
        surf.blit(_track_sprite(length, track_h, colors, wheels, wheeled), (4, ty))
    hx0 = 4 + int(length * 0.02)
    hx1 = hx0 + length - int(length * 0.04)
    hy0 = cy - hull_w // 2
    hy1 = cy + hull_w // 2
    nose = int(length * 0.12)
    points = [
        (hx0 + nose, hy0), (hx1 - 6, hy0 + 2), (hx1, cy), (hx1 - 6, hy1 - 2),
        (hx0 + nose, hy1), (hx0, cy),
    ]
    pygame.draw.polygon(surf, hull, points)
    inner = [(x + (hx1 - x) * 0.0, y + (cy - y) * 0.25) for x, y in points]
    pygame.draw.polygon(surf, _mix(hull, (255, 255, 255), 0.06), [(x + 3, y) for x, y in inner])
    panel_x = hx0 + nose + int(length * 0.2)
    pygame.draw.line(surf, _shade(hull, 0.7), (panel_x, hy0 + 2), (panel_x, hy1 - 2), 1)
    panel_x2 = hx0 + int(length * 0.62)
    pygame.draw.line(surf, _shade(hull, 0.7), (panel_x2, hy0 + 2), (panel_x2, hy1 - 2), 1)
    engine_x = hx1 - int(length * 0.14)
    pygame.draw.rect(surf, _shade(hull, 0.85), (engine_x, hy0 + 4, length - (engine_x - hx0) - 6, hull_w - 8), border_radius=3)
    for gy in range(hy0 + 5, hy1 - 5, 4):
        pygame.draw.line(surf, _shade(hull, 0.65), (engine_x + 2, gy), (hx1 - 6, gy), 1)
    hatch_x = hx0 + int(length * 0.3)
    pygame.draw.circle(surf, _shade(hull, 1.12), (hatch_x, cy - hull_w // 4), 3)
    pygame.draw.circle(surf, _shade(hull, 0.6), (hatch_x, cy - hull_w // 4), 3, 1)
    pygame.draw.polygon(surf, _shade(hull, 0.55), points, 1)
    return surf


def _turret_sprite(spec, colors):
    sp = spec.sprite
    width = int(sp.get('width', 32))
    turret = sp.get('turret', {})
    shape = turret.get('shape', 'rounded')
    tl = int(turret.get('l', 26))
    tw = int(turret.get('w', 22))
    gun_len = int(sp.get('gun_len', 34))
    casemate = shape == 'casemate' or spec.no_turret
    body_color = colors['turret'] if not casemate else colors['hull']
    surf_w = tl + gun_len + 10
    surf_h = max(tw + 6, width // 2 + 8)
    surf = pygame.Surface((surf_w, surf_h), pygame.SRCALPHA)
    cx = tl // 2 + 2
    cy = surf_h // 2
    if shape in ('rounded', 'horseshoe'):
        rect = pygame.Rect(cx - tl // 2, cy - tw // 2, tl, tw)
        pygame.draw.ellipse(surf, body_color, rect)
        pygame.draw.ellipse(surf, _shade(body_color, 0.6), rect, 1)
    elif shape == 'square':
        rect = pygame.Rect(cx - tl // 2, cy - tw // 2, tl, tw)
        pygame.draw.rect(surf, body_color, rect, border_radius=3)
        pygame.draw.rect(surf, _shade(body_color, 0.6), rect, 1, border_radius=3)
    elif shape == 'trapezoid':
        pts = [(cx - tl // 2, cy - tw // 2 + 3), (cx + tl // 2, cy - tw // 2),
               (cx + tl // 2, cy + tw // 2), (cx - tl // 2, cy + tw // 2 - 3)]
        pygame.draw.polygon(surf, body_color, pts)
        pygame.draw.polygon(surf, _shade(body_color, 0.6), pts, 1)
    elif shape == 'wedge':
        pts = [(cx - tl // 2, cy - tw // 2), (cx + tl // 2 - 4, cy - tw // 2 + 4),
               (cx + tl // 2, cy), (cx + tl // 2 - 4, cy + tw // 2 - 4), (cx - tl // 2, cy + tw // 2)]
        pygame.draw.polygon(surf, body_color, pts)
        pygame.draw.polygon(surf, _shade(body_color, 0.6), pts, 1)
    elif shape == 'dome':
        rect = pygame.Rect(cx - tl // 2, cy - tw // 2, tl, tw)
        pygame.draw.ellipse(surf, body_color, rect)
        pygame.draw.ellipse(surf, _shade(body_color, 0.6), rect, 1)
        pygame.draw.rect(surf, _shade(body_color, 0.85), (cx - tl // 2, cy - 3, tl, 6))
    elif shape == 'casemate':
        pts = [(cx - tl // 2, cy - tw // 2 + 2), (cx + tl // 2 + int(tl * 0.3), cy - tw // 2),
               (cx + tl // 2 + int(tl * 0.3), cy + tw // 2), (cx - tl // 2, cy + tw // 2 - 2)]
        pygame.draw.polygon(surf, body_color, pts)
        pygame.draw.polygon(surf, _shade(body_color, 0.6), pts, 1)
    else:
        rect = pygame.Rect(cx - tl // 2, cy - tw // 2, tl, tw)
        pygame.draw.ellipse(surf, body_color, rect)
    pygame.draw.circle(surf, _shade(body_color, 1.1), (cx - tl // 6, cy), 3)
    pygame.draw.circle(surf, _shade(body_color, 0.55), (cx - tl // 6, cy), 3, 1)
    barrel_color = _mix(colors['dark'], (40, 40, 40), 0.4)
    barrel_h = max(3, tw // 6)
    barrel_x = cx + tl // 2 - 2
    pygame.draw.rect(surf, barrel_color, (barrel_x, cy - barrel_h // 2 - 1, gun_len, barrel_h + 2), border_radius=2)
    pygame.draw.rect(surf, _shade(barrel_color, 1.3), (barrel_x, cy - barrel_h // 2 - 1, gun_len, 1))
    brake_w = max(5, gun_len // 7)
    pygame.draw.rect(surf, _shade(barrel_color, 0.75), (barrel_x + gun_len - brake_w, cy - barrel_h - 1, brake_w, barrel_h * 2 + 2), border_radius=1)
    pygame.draw.circle(surf, _shade(body_color, 0.7), (cx + tl // 2 - 1, cy), barrel_h + 2)
    return surf


def body_sprite(spec, colors):
    key = ('body', spec.era, spec.id)

    def factory():
        path = _asset_path(spec.era, spec.id, 'body')
        if path.is_file():
            return pygame.image.load(str(path)).convert_alpha()
        return _hull_sprite(spec, colors)

    return _cached(key, factory)


def turret_sprite(spec, colors):
    key = ('turret', spec.era, spec.id)

    def factory():
        path = _asset_path(spec.era, spec.id, 'turret')
        if path.is_file():
            return pygame.image.load(str(path)).convert_alpha()
        return _turret_sprite(spec, colors)

    return _cached(key, factory)


def team_marker(spec, colors, team):
    if team == 'solo':
        return (235, 205, 90)
    if team == 'red':
        return (255, 92, 92)
    return (96, 156, 255)


def rotate_surface(surface, angle_deg):
    """Поворот с плавным масштабированием; угол в градусах против часовой стрелки pygame."""
    rot = pygame.transform.rotate(surface, angle_deg)
    return rot, rot.get_rect()
