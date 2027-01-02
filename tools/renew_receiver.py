"""Renew one installed Personal Team receiver, using only Xcode and paired Wi-Fi."""
import argparse
import asyncio
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from coredevice_send import CoreDevice, Unavailable
from send_photos import RECEIVER, ROOT

HOME = Path.home()
DATA = BASE / 'state/renewal'
STATUS = DATA / 'status.json'
LABEL = 'com.danial.takeport.renew'
AGENT = HOME / 'Library/LaunchAgents' / (LABEL + '.plist')
CACHES = (HOME / 'Library/Developer/Xcode/UserData/Provisioning Profiles',
          HOME / 'Library/MobileDevice/Provisioning Profiles')
WINDOW = 72 * 3600
INTERVAL = 3 * 3600
APP = DATA / 'build/Build/Products/Debug-iphoneos/TakePort.app'


class Stop(Exception):
    """Only fixed, non-sensitive messages may enter status or notifications."""


def require(condition, message):
    if not condition:
        raise Stop(message)


def save(state):
    tmp = STATUS.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, indent=2) + '\n')
    tmp.replace(STATUS)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def tree_hash(root):
    h = hashlib.sha256()
    for path in sorted(root.rglob('*')):
        require(not path.is_symlink(), 'Unexpected source link.')
        if path.is_file():
            h.update(str(path.relative_to(root)).encode() + b'\0')
            h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def snapshot():
    # Never build a changing checkout on the timer. Pin reviewed inputs at setup.
    paths = subprocess.check_output(['/usr/bin/git', 'ls-files', '-z', 'ios'], cwd=BASE)
    files = [p for p in os.fsdecode(paths).split('\0') if p and not p.endswith('.md')]
    # Allow a reviewed local upgrade before the release commit.
    if 'TakePortShare' in (BASE/'ios/TakePort.xcodeproj/project.pbxproj').read_text():
        files = sorted(set(files) | {'ios/SharedFiles.swift','ios/FilesView.swift',
                                      'ios/Share/Info.plist','ios/Share/ShareController.swift'})
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        root = Path(tmp) / 'source'
        for name in files + ['ios/Signing.local.xcconfig']:
            path = BASE / name
            require(path.resolve() == path and path.is_file(), 'Missing or linked iOS source.')
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, root / name)
        key = tree_hash(root)
        dest = DATA / key
        if not dest.exists():
            root.rename(dest)
        require(tree_hash(dest) == key, 'Source snapshot changed.')
        return key


def profile(path):
    raw = subprocess.check_output(['/usr/bin/security', 'cms', '-D', '-i', path],
                                  stderr=subprocess.DEVNULL, timeout=10)
    return plistlib.loads(raw)


def matches(p, team, serial, bundle=RECEIVER):
    return (p.get('LocalProvision') is True and p.get('IsXcodeManaged') is True
            and p.get('TeamIdentifier') == [team] and p.get('ProvisionedDevices') == [serial]
            and p.get('Entitlements', {}).get('application-identifier') == team + '.' + bundle)


def expiry(p):
    return int(p['ExpirationDate'].replace(tzinfo=timezone.utc).timestamp())


def signed(app, team, serial):
    subprocess.run(['/usr/bin/codesign', '--verify', '--strict', app], check=True,
                   capture_output=True, timeout=30)
    info = plistlib.loads((app / 'Info.plist').read_bytes())
    p = profile(app / 'embedded.mobileprovision')
    require(info['CFBundleIdentifier'] == RECEIVER and matches(p, team, serial),
            'Unexpected receiver, account or provisioning profile.')
    end = expiry(p)
    if int(info['CFBundleVersion']) >= 6:
        plugin = app/'PlugIns/TakePortShare.appex'
        subprocess.run(['/usr/bin/codesign','--verify','--strict',plugin],check=True,
                       capture_output=True,timeout=30)
        child = plistlib.loads((plugin/'Info.plist').read_bytes())
        signing = profile(plugin/'embedded.mobileprovision')
        require(child['CFBundleIdentifier'] == RECEIVER+'.share'
                and child['CFBundleVersion'] == info['CFBundleVersion']
                and child['CFBundleShortVersionString'] == info['CFBundleShortVersionString']
                and matches(signing,team,serial,RECEIVER+'.share'), 'Check the Share extension signature.')
        end = min(end,expiry(signing))
    return [info['CFBundleShortVersionString'], info['CFBundleVersion']], end


def restore():
    for i, cache in enumerate(CACHES):
        for backup in (DATA / f'held-{i}').glob('*.mobileprovision'):
            target = cache / backup.name
            if not target.exists():
                backup.rename(target)
            elif backup.read_bytes() == target.read_bytes():
                backup.unlink()
            else:
                # Xcode replaced this file. Preserve both without overwriting either.
                backup.rename(backup.with_suffix(f'.{time.time_ns()}.saved'))


@contextmanager
def refresh_cache(team, serial, threshold):
    try:
        for i, cache in enumerate(CACHES):
            held = DATA / f'held-{i}'
            held.mkdir(exist_ok=True)
            for path in list(cache.glob('*.mobileprovision')):
                if path.is_symlink():
                    continue
                try:
                    p = profile(path)
                except (subprocess.SubprocessError, plistlib.InvalidFileException):
                    continue
                if (matches(p, team, serial) or matches(p, team, serial, RECEIVER+'.share')) and expiry(p) <= threshold:
                    path.rename(held / path.name)
        yield
    finally:
        restore()


def build(source, team, serial, threshold):
    with refresh_cache(team, serial, threshold), (DATA / 'last-build.log').open('wb') as log:
        cmd = ['/usr/bin/xcrun', 'xcodebuild', '-project', str(source / 'ios/TakePort.xcodeproj'),
               '-scheme', 'TakePort', '-configuration', 'Debug', '-destination', 'platform=iOS,id=' + serial,
               '-destination-timeout', '20', '-derivedDataPath', str(DATA / 'build'),
               '-allowProvisioningUpdates', 'clean', 'build']
        env = dict(os.environ, DEVELOPER_DIR='/Applications/Xcode.app/Contents/Developer')
        with subprocess.Popen(cmd, cwd=source, env=env, stdout=log, stderr=subprocess.STDOUT) as proc:
            try:
                result = proc.wait(timeout=360)
            except subprocess.TimeoutExpired:
                # Let Xcode cancel its own signing subprocesses before terminating.
                proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise Stop('Xcode timed out. Check signing permission in Keychain.')
        require(result == 0, 'Xcode build failed. Check account and signing access.')


async def inventory(phone, version):
    await phone.require_wifi()
    result = await phone.command('device', 'info', 'apps', '--device', phone.serial,
                                 '--bundle-id', RECEIVER)
    apps = [a for a in result['apps'] if a['bundleIdentifier'] == RECEIVER]
    require(len(apps) == 1 and apps[0].get('builtByDeveloper') is True
            and [apps[0]['version'], apps[0]['bundleVersion']] == version and apps[0].get('url'),
            'Receiver missing or version changed. Review the installed build.')
    return digest(apps[0]['url'])


async def idle(phone):
    items = await phone.listing()
    require(not any(name.endswith(('.part', '.payload', '.working', '.ready', '.commit', '.tpchunk', '.discard'))
                    for name in items), 'Transfer pending. Will retry.')
    if 'receiver.json' in items:
        beat = await phone.read_json('receiver.json', items)
        require(time.time() - float(beat['time']) > 15, 'Receiver active. Will retry.')


def pinned(state):
    source = DATA / state['source']
    require(source.parent == DATA and source.is_dir() and not source.is_symlink()
            and tree_hash(source) == state['source'], 'Review the signing snapshot.')
    return source


def candidate(state, team, serial):
    source = pinned(state)
    threshold = max(state['expires'], int(time.time()) + WINDOW)
    if state.get('candidate', 0) <= threshold or not APP.is_dir():
        build(source, team, serial, threshold)
    version, end = signed(APP, team, serial)
    require(version == state['version'] and end > threshold,
            'Xcode did not produce a matching receiver with a later expiry.')
    state['candidate'] = end
    save(state)
    return end


async def renew(state, phone, team):
    if not state.get('now') and time.time() < state['expires'] - WINDOW:
        return 'Current'
    require(state['target'] == digest(phone.serial + ':' + team), 'Configured account or iPhone changed.')
    require(await inventory(phone, state['version']) == state['install'],
            'Installation changed outside renewal. Verify before running setup again.')
    await idle(phone)
    end = candidate(state, team, phone.serial)
    with (DATA.parent / 'receiver-install.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stop('Sender busy. Will retry.')
        require(await inventory(phone, state['version']) == state['install'], 'Installation changed.')
        await idle(phone)
        await phone.require_wifi()
        result = await phone.command('device', 'install', 'app', '--device', phone.serial,
                                     str(APP), timeout=100)
        installed = result.get('installedApplications', [])
        require(len(installed) == 1 and installed[0].get('bundleID') == RECEIVER,
                'Unexpected installation response. Check the iPhone.')
        state.update(install=await inventory(phone, state['version']), expires=end,
                     renewed=int(time.time()), now=False)
        state.pop('candidate', None)
        state.pop('alerted', None)
        save(state)
        return 'Renewed over Wi-Fi'


def configure_agent():
    job = dict(Label=LABEL, ProgramArguments=[sys.executable, str(Path(__file__).resolve())],
               WorkingDirectory=str(BASE), RunAtLoad=True, StartInterval=INTERVAL,
               Umask=0o077, ProcessType='Background')
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    if AGENT.exists():
        require(plistlib.loads(AGENT.read_bytes()) == job, 'Existing agent differs. Check its path.')
    else:
        with AGENT.open('xb') as f:
            plistlib.dump(job, f)
    domain = f'gui/{os.getuid()}'
    existing = subprocess.run(['launchctl', 'print', domain + '/' + LABEL], capture_output=True)
    cmd = ['kickstart', domain + '/' + LABEL] if not existing.returncode else ['bootstrap', domain, str(AGENT)]
    subprocess.run(['/bin/launchctl', *cmd], check=True, capture_output=True)


def notify(state):
    now = int(time.time())
    if state['expires'] - now < 36 * 3600 and now - state.get('alerted', 0) >= 12 * 3600:
        script = ('display notification "Check Wi-Fi, Xcode signing and renewal status on this Mac." '
                  'with title "TakePort receiver needs attention"')
        try:
            subprocess.run(['/usr/bin/osascript', '-e', script], capture_output=True, check=True, timeout=8)
            state['alerted'] = now
        except (OSError, subprocess.SubprocessError):
            pass


def show(state):
    print(state['result'])
    for key, value in [('Last check', state['checked']), ('Last renewal', state.get('renewed')),
                       ('Renewal window', state['expires'] - WINDOW), ('Profile expires', state['expires'])]:
        if value:
            print(key, datetime.fromtimestamp(value).astimezone().isoformat())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    option = parser.add_mutually_exclusive_group()
    option.add_argument('--enable', type=Path, metavar='INSTALLED_APP')
    option.add_argument('--renew-now', action='store_true', help='Perform one early renewal using the existing baseline')
    option.add_argument('--test-signing', action='store_true', help='Sign a local test build without installing')
    option.add_argument('--status', action='store_true')
    parser.add_argument('--now', action='store_true', help='Request an early renewal at setup')
    args = parser.parse_args()
    if args.now and not args.enable:
        parser.error('--now requires --enable')
    if args.status:
        show(json.loads(STATUS.read_bytes()))
        return 0
    os.umask(0o077)
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (DATA / 'worker.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        restore()
        state = {} if args.enable else json.loads(STATUS.read_bytes())
        failed = False
        try:
            serial = json.loads((BASE / 'device.json').read_bytes())['serial']
            config = (BASE / 'ios/Signing.local.xcconfig').read_text()
            team = re.fullmatch(r'\s*DEVELOPMENT_TEAM\s*=\s*([A-Z0-9]{10})\s*', config)
            require(team and serial, 'Check the local team and device configuration.')
            phone = CoreDevice(serial, RECEIVER, ROOT)
            if args.test_signing:
                require(state['target'] == digest(serial + ':' + team[1]), 'Account or device changed.')
                require(not state.get('candidate'), 'Pending install. Wait for renewal.')
                asyncio.run(phone.require_wifi())
                print('Building a local copy only. Check Keychain if macOS requests permission.', flush=True)
                build(pinned(state), team[1], serial, 0)
                version, end = signed(APP, team[1], serial)
                require(version == state['version'] and end > time.time(), 'Check the signed build.')
                print('Local signing succeeded. No installation requested.')
                return 0
            if args.enable:
                version, end = signed(args.enable.resolve(), team[1], serial)
                installed = asyncio.run(inventory(phone, version))
                state = dict(source=snapshot(), target=digest(serial + ':' + team[1]), install=installed,
                             version=version, expires=end, now=args.now, result='Configured')
            else:
                if args.renew_now:
                    state['now'] = True
                state['result'] = asyncio.run(renew(state, phone, team[1]))
        except Exception as exc:
            if args.enable or args.test_signing:
                raise
            failed = True
            if isinstance(exc, Stop):
                state['result'] = str(exc)
            elif isinstance(exc, (Unavailable, TimeoutError)):
                state['result'] = 'Wireless device unavailable. Will retry.'
            else:
                state['result'] = 'Renewal incomplete. Check locally. ' + type(exc).__name__
            notify(state)
        if args.renew_now:
            state['now'] = False
        state['checked'] = int(time.time())
        save(state)
        show(state)
    if args.enable:
        configure_agent()
    return int(failed)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Stop as exc:
        sys.exit(str(exc))
    except BlockingIOError:
        sys.exit('Renewal already running.')
    except Exception as exc:
        sys.exit('Check local setup. ' + type(exc).__name__)
