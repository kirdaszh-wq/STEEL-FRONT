import math


class HitResult:
    PENETRATION = 'penetration'
    RICOCHET = 'ricochet'
    BLOCKED = 'blocked'


def normalize_angle_deg(angle):
    return abs((angle % 180.0 + 180.0) % 180.0 - 180.0)


def impact_angle(shot_angle, armor_face_angle):
    """Угол между вектором снаряда и нормалью брони в градусах (0 = фронтальное попадание)."""
    diff = (shot_angle - armor_face_angle + math.pi) % (2 * math.pi) - math.pi
    return abs(math.degrees(diff))


def effective_armor(base_armor, angle_deg, normalization=1.4):
    """Приведённая толщина брони с учётом угла встречи."""
    ang = min(89.0, abs(angle_deg))
    return base_armor / max(0.05, math.cos(math.radians(ang))) * normalization


def resolve_hit(base_armor, shot_penetration, angle_deg, ricochet_angle, rng=None):
    """
    Определяет исход попадания по приведённой броне и пробитию.
    Возвращает (result, damage_multiplier).
    """
    ang = abs(angle_deg)
    if ang >= ricochet_angle:
        return HitResult.RICOCHET, 0.0
    eff = effective_armor(base_armor, ang)
    if eff > shot_penetration * 1.15:
        return HitResult.BLOCKED, 0.0
    if eff > shot_penetration * 0.85:
        margin = (shot_penetration * 1.15 - eff) / (shot_penetration * 0.3)
        chance = max(0.0, min(1.0, margin))
        roll = rng.random() if rng is not None else 0.5
        if roll > chance:
            return HitResult.BLOCKED, 0.0
    falloff = max(0.55, 1.0 - 0.35 * (eff / max(1.0, shot_penetration)))
    return HitResult.PENETRATION, falloff


def face_armor(profile, hit_point, tank_x, tank_y, hull_angle, turret_angle=None):
    """
    Возвращает (броня, угол встречи, зона) для точки попадания по корпусу танка.
    profile: dict с front/side/rear корпуса (или башни при turret=True).
    """
    dx = hit_point[0] - tank_x
    dy = hit_point[1] - tank_y
    local = math.atan2(dy, dx) - hull_angle
    deg = abs(math.degrees((local + math.pi) % (2 * math.pi) - math.pi))
    if deg < 55:
        return profile['front'], local, 'front'
    if deg > 125:
        return profile['rear'], local, 'rear'
    return profile['side'], local, 'side'
