import json
from pathlib import Path

from steelfront.eras.registry import DATA_DIR


class VehicleSpec:
    def __init__(self, era, faction, spec):
        self.era = era
        self.faction = faction
        self.id = spec['id']
        self.name = spec['name']
        self.cls = spec['class']
        self.year = int(spec['year'])
        self.mass = float(spec['mass'])
        self.hp = int(spec['hp'])
        speed = spec['speed']
        self.max_speed = float(speed['max']) * 2.2
        self.reverse_speed = self.max_speed * 0.5
        self.accel = float(speed['accel'])
        self.hull_turn = float(speed['hull_turn'])
        self.turret_turn = float(speed['turret_turn'])
        armor = spec['armor']
        self.hull_armor = {k: float(v) for k, v in armor['hull'].items()}
        self.turret_armor = {k: float(v) for k, v in armor['turret'].items()}
        self.gun = dict(spec['gun'])
        self.hull_gun = dict(spec['hull_gun']) if spec.get('hull_gun') else None
        self.no_turret = bool(spec.get('no_turret'))
        self.sprite = dict(spec.get('sprite', {}))
        self.radius = max(16.0, self.sprite.get('length', 64) * 0.42)

    def ammo_ids(self):
        ids = list(self.gun.get('ammo', []))
        if self.hull_gun:
            ids += self.hull_gun.get('ammo', [])
        seen = []
        for a in ids:
            if a not in seen:
                seen.append(a)
        return seen


_cache = {}


def _load_era(era):
    if era in _cache:
        return _cache[era]
    vehicles = {}
    folder = DATA_DIR / 'vehicles' / era
    for path in sorted(folder.glob('*.json')):
        raw = json.loads(path.read_text(encoding='utf-8'))
        faction = raw['faction']
        for spec in raw['vehicles']:
            vehicles[spec['id']] = VehicleSpec(era, faction, spec)
    if not vehicles:
        raise RuntimeError(f'no vehicles for era {era}')
    _cache[era] = vehicles
    return vehicles


def load_catalog(era):
    return _load_era(era)


def get_vehicle(era, vehicle_id):
    return _load_era(era)[vehicle_id]


def vehicles_by_faction(era):
    result = {}
    for vehicle in _load_era(era).values():
        result.setdefault(vehicle.faction, []).append(vehicle)
    for faction in result:
        result[faction].sort(key=lambda v: (v.year, v.name))
    return result


def default_vehicle(era, faction):
    return vehicles_by_faction(era).get(faction, [None])[0]
