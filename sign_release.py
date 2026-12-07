import argparse
import base64
import hashlib
import json
from pathlib import Path
from cryptography.hazmat.primitives import serialization

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description='Sign the STEEL FRONT executable release manifest.')
parser.add_argument('--exe', required=True)
parser.add_argument('--private-key', default='STEEL_FRONT_release_private.pem')
parser.add_argument('--version-file', default='version.json')
parser.add_argument('--out', required=True)
args = parser.parse_args()
exe = ROOT / args.exe
key_path = ROOT / args.private_key
version_path = ROOT / args.version_file
if not exe.is_file():
    raise SystemExit(f'EXE not found: {exe}')
if not key_path.is_file():
    raise SystemExit(f'Private key not found: {key_path.name}')
version = json.loads(version_path.read_text(encoding='utf-8'))
manifest = {
    'game_version': str(version['game_version']),
    'protocol': int(version['protocol']),
    'release_code': str(version['release_code']),
    'exe_sha256': hashlib.sha256(exe.read_bytes()).hexdigest(),
}
key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
canonical = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode('utf-8')
manifest['signature'] = base64.b64encode(key.sign(canonical)).decode('ascii')
out = ROOT / args.out
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
print(f'Signed release manifest: {out}')
