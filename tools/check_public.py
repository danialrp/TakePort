"""Check the Git index for common project-specific privacy mistakes. No network I/O."""
import json
from pathlib import Path
import re
import subprocess
import sys

PRIVATE = re.compile(
    r'(^|/)(state|dist|DerivedData|xcuserdata|\.venv)(/|$)|'
    r'(^|/)(device(?:\.[^/]+)?\.json|\.env(?:\.[^/]+)?)$|'
    r'\.(local\.xcconfig|mobileprovision|provisionprofile|p8|p12|pfx|pem|key|cer|'
    r'log|ips|crash|sqlite|db|xcuserstate|xcresult|xcarchive|app|logarchive|fcpxmld?|mov|mp4|m4v|mxf)(/|$)', re.I)
PATTERNS = {
    'personal path': rb'/(?:Users|home)/[^/$\s]+/|/var/folders/\w+/',
    'device identifier': rb'\b[0-9a-f]{8}-[0-9a-f]{16}\b',
    'device model': rb'\b(?:Mac(?:Book(?:Air|Pro)?|mini|Pro|Studio)?|iPhone|iPad)\d+,\d+\b',
    'system build': rb'\b(?:macOS|iOS|iPhoneOS|Swift|Xcode|CPython)\s+\d+\.\d+(?:\.\d+|\s+\(\d+[A-Z])',
    'signing team': rb'\b(?:DEVELOPMENT_TEAM|DevelopmentTeam)\s*=\s*"?[A-Z0-9]{10}\b',
    'private key or token': rb'-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:gh[pousr]_|github_pat_)[\w]{15,}',
    'email address': rb'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b',
    'local IP address': rb'\b(?:192\.168|172\.(?:1[6-9]|2\d|3[01])|10\.\d{1,3})\.\d+\.\d+\b',
}


def local_values():
    values = []
    profile = Path('device.json')
    if profile.is_file():
        values.append(json.loads(profile.read_bytes()).get('serial', ''))
    config = Path('ios/Signing.local.xcconfig')
    if config.is_file():
        values.extend(re.findall(r'(?m)^\s*DEVELOPMENT_TEAM\s*=\s*"?([A-Za-z0-9]+)', config.read_text()))
    return [v.lower().encode() for v in values if len(v) >= 6]


def findings(path, data, identifiers):
    if path != 'device.example.json' and PRIVATE.search(path):
        yield 'private file'
    if path == 'device.example.json' and json.loads(data).get('serial') != '':
        yield 'nonempty sample device identifier'
    if any(value in data.lower() for value in identifiers):
        yield 'local identifier'
    if b'\x00' not in data:
        for label, pattern in PATTERNS.items():
            if re.search(pattern, data, re.I):
                yield label


def main():
    identifiers = local_values()
    files = subprocess.check_output(['git', 'ls-files', '--stage', '-z']).split(b'\x00')
    failed = False
    for entry in filter(None, files):
        meta, name = entry.split(b'\t', 1)
        mode, oid, stage = meta.split()
        if stage != b'0' or mode == b'160000':
            sys.exit('Resolve unmerged files or review submodules before publishing.')
        data = subprocess.check_output(['git', 'cat-file', 'blob', oid])
        for label in findings(name.decode(), data, identifiers):
            print(f'Privacy check failed ({label}). Review staged object {oid[:10].decode()}.', file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == '__main__':
    sys.exit(main())
