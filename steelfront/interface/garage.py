import math

import pygame

from steelfront.interface.theme import ACCENT, ACCENT_BRIGHT, PANEL, TEXT, TEXT_DIM, fonts, text
from steelfront.vehicles.sprites import body_sprite, turret_sprite


def draw_vehicle_preview(surface, spec, colors, center, scale=1.6):
    body = body_sprite(spec, colors)
    turret = turret_sprite(spec, colors)
    if scale != 1.0:
        size = (int(body.get_width() * scale), int(body.get_height() * scale))
        body = pygame.transform.smoothscale(body, size)
        size = (int(turret.get_width() * scale), int(turret.get_height() * scale))
        turret = pygame.transform.smoothscale(turret, size)
    body_rot = pygame.transform.rotate(body, 90)
    turret_rot = pygame.transform.rotate(turret, 90)
    surface.blit(body_rot, body_rot.get_rect(center=center))
    surface.blit(turret_rot, turret_rot.get_rect(center=center))


def draw_garage(surface, spec, colors, rect):
    fonts_dict = fonts()
    draw_vehicle_preview(surface, spec, colors, rect.center, scale=1.8)
    cx = rect.centerx
    text(surface, spec.name, 'title', ACCENT_BRIGHT, (cx, rect.y + 16), center=True)
    text(surface, f'{spec.cls.upper()}  ·  {spec.year}', 'small', TEXT_DIM, (cx, rect.y + 54), center=True)
    rows = [
        ('Прочность', spec.hp, 2200, TEXT),
        ('Масса, т', spec.mass, 70.0, TEXT),
        ('Скорость', int(spec.max_speed / 2.2), 100, TEXT),
        ('Поворот корпуса', spec.hull_turn, 55, TEXT),
        ('Скорость башни', spec.turret_turn, 55, TEXT),
        ('Броня корпуса (лоб/борт/корма)', None, None, TEXT),
        ('Броня башни (лоб/борт/корма)', None, None, TEXT),
        ('Орудие', None, None, ACCENT_BRIGHT),
    ]
    y = rect.y + 92
    stat_x = cx - 250
    for label, value, max_value, color in rows:
        if label == 'Орудие':
            gun = spec.gun
            text(surface, f"{gun['name']} — урон {gun['damage']}, пробитие {gun['penetration']}",
                 'small', color, (stat_x, y), shadow=False)
            text(surface, f"перезарядка {gun['reload']:.1f} с", 'small', TEXT_DIM, (stat_x, y + 20), shadow=False)
            y += 52
            continue
        if value is None:
            if 'корпуса' in label:
                armor = spec.hull_armor
            else:
                armor = spec.turret_armor
            text(surface, f"{label}:  {int(armor['front'])} / {int(armor['side'])} / {int(armor['rear'])}",
                 'small', color, (stat_x, y), shadow=False)
            y += 26
            continue
        text(surface, f'{label}: {int(value) if float(value).is_integer() else value}', 'small', color,
             (stat_x, y), shadow=False)
        bar_x = stat_x + 250
        pygame.draw.rect(surface, (20, 22, 20), (bar_x, y + 4, 160, 10))
        ratio = max(0.05, min(1.0, float(value) / max_value))
        pygame.draw.rect(surface, ACCENT, (bar_x, y + 4, int(160 * ratio), 10))
        y += 26
