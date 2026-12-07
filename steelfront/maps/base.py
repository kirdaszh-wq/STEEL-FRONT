import json
from pathlib import Path

from steelfront.eras.registry import DATA_DIR

BLOCKS_MOVEMENT = {'building', 'ruin', 'rock', 'tree', 'bunker', 'wall'}
DESTRUCTIBLE = {'ruin', 'tree'}
SPEED_FACTORS = {'road': 1.3, 'mud': 0.7, 'water': 0.4}

_cache = {}


class MapData:
    def __init__(self, raw):
        self.id = raw['id']
        self.name = raw['name']
        self.era = raw['era']
        self.width = int(raw['width'])
        self.height = int(raw['height'])
        self.theme = raw.get('theme', 'field')
        self.raw_obstacles = raw.get('obstacles', [])
        self.terrain = [(o['x'], o['y'], o['w'], o['h'], SPEED_FACTORS[o['type']])
                        for o in self.raw_obstacles if o['type'] in SPEED_FACTORS]
        self.spawn_points = {team: [tuple(p) for p in pts] for team, pts in raw.get('spawn_points', {}).items()}

    @property
    def rects(self):
        return [(o['x'], o['y'], o['w'], o['h']) for o in self.raw_obstacles]

    def movement_rects(self):
        return [(o['x'], o['y'], o['w'], o['h']) for o in self.raw_obstacles if o['type'] in BLOCKS_MOVEMENT]

    def shell_rects(self):
        return [(o['x'], o['y'], o['w'], o['h']) for o in self.raw_obstacles if o['type'] in BLOCKS_MOVEMENT]

    def vision_rects(self):
        return self.shell_rects()

    def destructible_rects(self):
        return [(o['x'], o['y'], o['w'], o['h']) for o in self.raw_obstacles if o.get('hp')]

    def speed_factor_at(self, x, y):
        matched = [f for rx, ry, rw, rh, f in self.terrain
                   if rx <= x <= rx + rw and ry <= y <= ry + rh]
        return min(matched) if matched else 1.0

    def spawn_for(self, team, index):
        pts = self.spawn_points.get(team) or self.spawn_points.get('red', [(200, 200)])
        return pts[index % len(pts)]


def load_map(map_id):
    if map_id in _cache:
        return _cache[map_id]
    folder = DATA_DIR / 'maps'
    raw = json.loads((folder / f'{map_id}.json').read_text(encoding='utf-8'))
    data = MapData(raw)
    _cache[map_id] = data
    return data


def maps_for_era(era):
    result = []
    folder = DATA_DIR / 'maps'
    for path in sorted(folder.glob('*.json')):
        raw = json.loads(path.read_text(encoding='utf-8'))
        if raw.get('era') == era:
            result.append(MapData(raw))
    return result
