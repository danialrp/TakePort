"""Inspect a local TakePort deployment without importing media or contacting the phone."""
import json
import os
import plistlib
import sqlite3
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / 'state'
APP = Path.home() / 'Applications/TakePort.app'
LABEL = 'com.danial.iphone-import'
PLIST = Path.home() / 'Library/LaunchAgents' / (LABEL + '.plist')


def require(value, reason):
    if not value:
        raise ValueError(reason)


def project():
    require(Path(sys.prefix).resolve() == ROOT / '.venv', 'Run .venv/bin/python tools/doctor.py')
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    import importer
    config = json.loads((ROOT / 'device.json').read_text())
    require(config.get('serial') and config.get('apps') == importer.APPS, 'Check private device configuration')
    require(os.access(importer.PROBE, os.X_OK), 'ffprobe is unavailable')
    require(any(os.access(Path(folder) / 'ffmpeg', os.X_OK)
                for folder in ('/opt/homebrew/bin', '/usr/local/bin', '/opt/local/bin')),
            'ffmpeg is unavailable for review frames')
    require((ROOT/'device.json').stat().st_mode & 0o077 == 0, 'device.json permissions too broad')
    require(STATE.stat().st_mode & 0o077 == 0, 'Private state directory permissions too broad')
    for name in ('prefetch.py','preview_store.py','delete_clip.py','importer.py','send_photos.py','coredevice_send.py','Panel.swift','EditDesk.swift','edit_export.py','Files.swift','shared_files.py','Management.swift','management.py','Review.swift','ReviewMedia.swift','ReviewBrowser.swift','SendPhotos.swift','Health.swift','health.py','ios/README.md','design/TakePort.png'):
        require((ROOT / name).is_file(), 'Missing ' + name)
    return 'local environment, device config, permissions and helpers'


def application():
    info = plistlib.loads((APP/'Contents/Info.plist').read_bytes())
    require(info['TakePortProjectRoot'] == str(ROOT), 'Rebuild application from current root')
    require(info['CFBundleIdentifier'] == 'com.danial.takeport', 'Unexpected bundle ID')
    require(any(entry.get('NSMessage') == 'sendViaTakePort'
                and entry.get('NSRequiredContext', {}).get('NSTextContent') == 'FilePath'
                and 'NSFilenamesPboardType' in entry.get('NSSendTypes', [])
                for entry in info.get('NSServices', [])), 'Rebuild with the Finder file service')
    subprocess.run(['codesign','--verify','--strict',str(APP)],check=True,capture_output=True)
    resources = APP / 'Contents/Resources'
    require((resources/'TakePortMark.png').read_bytes() == (ROOT/'design/TakePort.png').read_bytes(), 'Header art differs')
    require((resources/info['CFBundleIconFile']).is_file(), 'Missing app icon')
    with zipfile.ZipFile(ROOT/'dist/TakePort.zip') as archive:
        require(archive.testzip() is None, 'Build archive damaged')
        for f in (APP/'Contents').rglob('*'):
            if f.is_file():
                require(archive.read(str(f.relative_to(APP.parent))) == f.read_bytes(), 'Build archive differs from installed app')
    return 'signed app '+info['CFBundleShortVersionString']+', embedded root, artwork and archived build'


def scanner():
    config = plistlib.loads(PLIST.read_bytes())
    require(config == plistlib.loads((ROOT/'dist'/PLIST.name).read_bytes()), 'LaunchAgent differs from rendered copy')
    require(config['Label'] == LABEL and config['WorkingDirectory'] == str(ROOT), 'LaunchAgent root or label mismatch')
    require(config['ProgramArguments'] == [str(ROOT/'.venv/bin/python'),str(ROOT/'importer.py')], 'Scanner command mismatch')
    require(config['StartInterval'] == 20 and config['RunAtLoad'], 'Scheduler configuration drift')
    job = subprocess.run(['launchctl','print',f'gui/{os.getuid()}/{LABEL}'],capture_output=True,text=True,check=True)
    for marker in ('working directory = '+str(ROOT),'program = '+str(ROOT/'.venv/bin/python'),str(ROOT/'importer.py')):
        require(marker in job.stdout, 'Loaded LaunchAgent paths differ from disk')
    return '20-second LaunchAgent loaded with project paths'


def history():
    db = sqlite3.connect((STATE/'history.sqlite').as_uri()+'?mode=ro',uri=True)
    try:
        require(db.execute('PRAGMA quick_check').fetchall()==[('ok',)],'History database integrity error')
        count = db.execute('SELECT count(*) FROM imports').fetchone()[0]
        db.execute('SELECT source,path FROM destinations LIMIT 1').fetchone()
    finally:
        db.close()
    dest = STATE/'destination.txt'
    root = Path(dest.read_text()) if dest.exists() else Path.home()/'Movies/iPhone'
    require(root.is_absolute() and root.is_dir(), 'Destination unavailable')
    return f'history database, {count} import records, destination present'


def status():
    mode = 'automatic' if (STATE/'auto-since').exists() else 'manual'
    queued = len(list(STATE.glob('request-*')))
    flags = [name for name in ('paused','progress.json','running.json') if (STATE/name).exists()]
    print('INFO',mode,queued,'queued',', '.join(flags))
    if (STATE/'paused').exists():
        return 'scanner paused by local flag'
    last = json.loads((STATE/'last-check.json').read_text())
    age = round(time.time()-last['checked'])
    print('INFO last scan',last['connection'],'age',age,'s, errors',last['errors'])
    require(not last['errors'], 'Scan errors reported, inspect private import log')
    if age > 70 and 'running.json' not in flags:
        raise ValueError('Stale last check, inspect loaded job')
    return 'last recorded scan (no device probe)'


if __name__ == '__main__':
    failures = 0
    for check in (project,application,scanner,history,status):
        try:
            print('OK',check())
        except Exception as exc:
            failures += 1
            print('FAIL',check.__name__,type(exc).__name__,str(exc) if type(exc) is ValueError else '')
    sys.exit(int(bool(failures)))
