import json
from pathlib import Path

from steelfront.eras.registry import DATA_DIR


class AmmoType:
    def __init__(self, ammo_id, era, spec):
        self.id = ammo_id
        self.era = era
        self.name = spec['name']
        self.short = spec['short']
        self.penetration = float(spec['penetration'])
        self.damage = float(spec['damage'])
        self.speed = float(spec['speed'])
        self.splash = float(spec.get('splash', 0.0))
        self.color = tuple(spec.get('color', (240, 240, 240)))
        self.ricochet_angle = float(spec.get('ricochet_angle', 70.0))


_cache = None


def load_ammo():
    global _cache
    if _cache is None:
        raw = json.loads((DATA_DIR / 'ammo' / 'ammo.json').read_text(encoding='utf-8'))
        _cache = {
            era: {aid: AmmoType(aid, era, spec) for aid, spec in types.items()}
            for era, types in raw.items()
        }
    return _cache


def ammo_for(era, ammo_ids):
    table = load_ammo()
    known = table.get(era, {})
    return [known[a] for a in ammo_ids if a in known]
