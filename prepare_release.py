import argparse
import base64
import json
import re
from pathlib import Path
from cryptography.hazmat.primitives import serialization

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description='Prepare STEEL FRONT release constants from version.json and developer key.')
parser.add_argument('--key', default='STEEL_FRONT_release_private.pem')
args = parser.parse_args()
version = json.loads((ROOT / 'version.json').read_text(encoding='utf-8'))
for field in ('game_version', 'protocol', 'release_code'):
    if field not in version:
        raise SystemExit(f'version.json: missing {field}')
key_path = ROOT / args.key
if not key_path.is_file():
    raise SystemExit(f'Developer private key not found: {key_path.name}. Keep it beside build_exe.bat; never distribute it.')
private_key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
public_key = private_key.public_key()
public_bytes = public_key.public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
public_b64 = base64.b64encode(public_bytes).decode('ascii')
source_path = ROOT / 'steelfront' / 'version.py'
source = source_path.read_text(encoding='utf-8-sig')
replacements = {
    r'^GAME_VERSION\s*=.*$': f'GAME_VERSION = {json.dumps(str(version["game_version"]))}',
    r'^PROTOCOL_VERSION\s*=.*$': f'PROTOCOL_VERSION = {int(version["protocol"])}',
    r'^RELEASE_CODE\s*=.*$': f'RELEASE_CODE = {json.dumps(str(version["release_code"]))}  # internal release identifier',
    r'^_RELEASE_PUBLIC_KEY_B64\s*=.*$': f'_RELEASE_PUBLIC_KEY_B64 = {json.dumps(public_b64)}',
}
for pattern, replacement in replacements.items():
    source, count = re.subn(pattern, replacement, source, count=1, flags=re.MULTILINE)
    if count != 1:
        raise SystemExit(f'Could not update source constant: {pattern}')
source_path.write_text(source, encoding='utf-8')
print(f'Prepared STEEL FRONT {version["game_version"]}; protocol {version["protocol"]}; public key embedded.')
