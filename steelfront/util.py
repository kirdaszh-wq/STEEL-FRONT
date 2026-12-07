import hashlib
import hmac
import json
import math
import os
import threading
import time
import traceback

from steelfront.version import GAME_VERSION, PROTOCOL_VERSION

KDF_ITERATIONS = 120_000


def _log_dir():
    base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    path = os.path.join(base, 'SteelFront')
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        return None
    return path


LOG_DIR = _log_dir()
LOG_LIMIT = 512 * 1024
_log_lock = threading.Lock()


def _append_log(name, text):
    if not LOG_DIR:
        return
    try:
        path = os.path.join(LOG_DIR, name)
        with _log_lock:
            if os.path.exists(path) and os.path.getsize(path) > LOG_LIMIT:
                return
            with open(path, 'a', encoding='utf-8') as log_file:
                log_file.write(text)
    except Exception:
        pass


def log_network_error(where, exc):
    _append_log('steelfront_network_errors.log',
                f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {where}: {repr(str(exc))[:300]}\n{traceback.format_exc()}\n")


def log_security_event(event):
    _append_log('steelfront_security.log', f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {str(event)[:300]!r}\n")


def clean_text(value, limit):
    text = ''.join(ch for ch in str(value) if ch.isprintable())
    return text.strip()[:limit]


def num(value, lo=-1e7, hi=1e7):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError('not a number')
    f = float(value)
    if not math.isfinite(f) or f < lo or f > hi:
        raise ValueError('number out of range')
    return f


def fnum(value, default=0.0, lo=-1e7, hi=1e7):
    try:
        return num(value, lo, hi)
    except (ValueError, TypeError):
        return default


def int_in(value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
        raise ValueError('bad integer')
    return value


def angle_diff(a, b):
    return abs((a - b + math.pi) % (2 * math.pi) - math.pi)


def _no_const(_name):
    raise ValueError('NaN/Infinity are not allowed')


def load_json_line(raw):
    msg = json.loads(raw.decode('utf-8'), parse_constant=_no_const)
    if not isinstance(msg, dict):
        raise ValueError('not an object')
    return msg


def plain_line(obj):
    return (json.dumps(obj, ensure_ascii=False, allow_nan=False) + '\n').encode('utf-8')


def derive_room_key(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, KDF_ITERATIONS)


def make_proof(room_key, server_nonce, client_nonce):
    return hmac.new(room_key, ('proof|%s|%s|%s|%s' % (server_nonce, client_nonce, GAME_VERSION, PROTOCOL_VERSION)).encode('ascii'),
                    hashlib.sha256).hexdigest()


def session_keys(room_key, server_nonce, client_nonce):
    base = ('%s|%s' % (server_nonce, client_nonce)).encode('ascii')
    c2s = hmac.new(room_key, b'c2s|' + base, hashlib.sha256).digest()
    s2c = hmac.new(room_key, b's2c|' + base, hashlib.sha256).digest()
    return c2s, s2c


def clamp(v, a, b):
    return max(a, min(b, v))
