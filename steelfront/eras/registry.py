import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / 'data'


def _load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def load_eras():
    return _load(DATA_DIR / 'eras.json')


def load_factions():
    return _load(DATA_DIR / 'factions.json')


def get_era(eras, era_id):
    if era_id not in eras:
        raise KeyError(f'unknown era: {era_id}')
    return eras[era_id]


def era_factions(factions, era_id):
    """Государства, доступные в выбранной эпохе (строгое разделение эпох)."""
    if era_id == 'wwii':
        ids = ['germany', 'ussr', 'usa', 'uk', 'france', 'japan']
    elif era_id == 'modern':
        ids = ['germany', 'russia', 'usa', 'uk', 'france', 'japan']
    else:
        raise KeyError(f'unknown era: {era_id}')
    return [(fid, factions[fid]) for fid in ids]
