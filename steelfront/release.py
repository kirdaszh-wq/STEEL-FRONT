import base64
import hashlib
import json
import sys
from pathlib import Path

import hmac

from steelfront.version import GAME_VERSION, PROTOCOL_VERSION, RELEASE_CODE, _RELEASE_PUBLIC_KEY_B64
from steelfront.util import log_security_event


def executable_path():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve()
    return Path(__file__).resolve()


def verify_official_release():
    """
    Проверяет подпись манифеста release.json и SHA-256 текущего исполняемого файла.
    В режиме запуска из исходников (без release.json) проверка пропускается.
    """
    executable = executable_path()
    manifest_path = executable.parent / 'release.json'
    if not getattr(sys, 'frozen', False) and not manifest_path.is_file():
        return True
    try:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        signature = base64.b64decode(manifest.pop('signature'), validate=True)
        canonical = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode('utf-8')
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        public_key = Ed25519PublicKey.from_public_bytes(base64.b64decode(_RELEASE_PUBLIC_KEY_B64))
        public_key.verify(signature, canonical)
        digest = hashlib.sha256(executable.read_bytes()).hexdigest()
        return (
            manifest.get('game_version') == GAME_VERSION
            and manifest.get('protocol') == PROTOCOL_VERSION
            and manifest.get('release_code') == RELEASE_CODE
            and hmac.compare_digest(str(manifest.get('exe_sha256', '')), digest)
        )
    except Exception as exc:
        log_security_event('release verification failed: ' + repr(exc)[:180])
        return False
