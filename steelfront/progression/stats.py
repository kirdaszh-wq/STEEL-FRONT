import json
import os
import threading

from steelfront.util import LOG_DIR

_lock = threading.Lock()


def _profile_path():
    return os.path.join(LOG_DIR or '.', 'profile.json')


def load_profile():
    path = _profile_path()
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return {
                'name': str(data.get('name', ''))[:15],
                'kills': int(data.get('kills', 0)),
                'deaths': int(data.get('deaths', 0)),
                'battles': int(data.get('battles', 0)),
                'era': str(data.get('era', 'wwii')),
                'vehicle': str(data.get('vehicle', '')),
            }
    except (OSError, ValueError):
        pass
    return {'name': '', 'kills': 0, 'deaths': 0, 'battles': 0, 'era': 'wwii', 'vehicle': ''}


def save_profile(profile):
    path = _profile_path()
    try:
        with _lock:
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(profile, fh, ensure_ascii=False, indent=2)
    except OSError:
        pass


def record_battle(profile, kills, deaths):
    profile['kills'] = int(profile.get('kills', 0)) + int(kills)
    profile['deaths'] = int(profile.get('deaths', 0)) + int(deaths)
    profile['battles'] = int(profile.get('battles', 0)) + 1
    profile['best_kills'] = max(int(profile.get('best_kills', 0)), int(kills))
    save_profile(profile)
