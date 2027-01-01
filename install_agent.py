"""Install a per-user login agent with a 20-second polling interval."""
from pathlib import Path
import argparse
import json
import os
import plistlib
import subprocess

label = 'com.danial.iphone-import'
base = Path(__file__).resolve().parent
domain = f'gui/{os.getuid()}'
agent = Path.home() / 'Library' / 'LaunchAgents' / (label+'.plist')
config = {
    'Label': label,
    'ProgramArguments': [str(base/'.venv/bin/python'), str(base/'importer.py')],
    'WorkingDirectory': str(base),
    'RunAtLoad': True, 'StartInterval': 20, 'ProcessType': 'Background',
    'StandardErrorPath': str(base/'state/agent-error.log'),
    'Umask': 0o077,
}
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--render',action='store_true',help='Only write the project copy in dist/')
args = parser.parse_args()
os.umask(0o077)
if args.render:
    target = base / 'dist' / agent.name
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(plistlib.dumps(config))
    subprocess.run(['plutil','-lint',str(target)],check=True)
    raise SystemExit(0)
for required in [base/'device.json', base/'.venv/bin/python', base/'importer.py']:
    if not required.is_file():
        raise SystemExit(f'Missing prerequisite: {required}')
serial = json.loads((base/'device.json').read_text()).get('serial')
if not isinstance(serial, str) or not serial.strip():
    raise SystemExit('Configure the paired device before enabling the scanner')
(base/'state').mkdir(exist_ok=True)
agent.parent.mkdir(exist_ok=True, parents=True)
with agent.open('xb') as f:
    plistlib.dump(config, f)
subprocess.run(['plutil','-lint',str(agent)],check=True)
subprocess.run(['launchctl','bootstrap',domain,str(agent)],check=True)
