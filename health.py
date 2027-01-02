"""Read-only diagnostics, plus explicitly confirmed cleanup of one unpublished job."""
import asyncio
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from uuid import UUID

from coredevice_send import CoreDevice, CHUNK_NAME, Unavailable
from send_photos import RECEIVER, ROOT
from tools import renew_receiver as renewal

BASE = Path(__file__).resolve().parent
STATE = BASE / 'state'


def valid(uid):
    try:
        return str(UUID(uid)).upper() == uid
    except (ValueError, AttributeError, TypeError):
        return False


def pending(items):
    groups = {}
    for name, entry in items.items():
        uid = name[:36]
        if not valid(uid):
            continue
        suffix = name[36:]
        if suffix not in ('.working','.ready','.commit','.payload','.part','.discard') and not CHUNK_NAME.fullmatch(name):
            continue
        group = groups.setdefault(uid, dict(id=uid, size=0, count=0, kind='Partial', canDiscard=True))
        if suffix in ('.working','.ready','.commit') or uid + '.json' in items:
            group.update(kind='Published · check receipt', canDiscard=False)
        elif suffix == '.discard' and group['canDiscard']:
            group.update(kind='Cleanup requested', canDiscard=False)
        elif suffix in ('.payload','.part') and group['canDiscard']:
            group['kind'] = 'Legacy payload' if suffix == '.payload' else 'Foreground partial'
        if suffix not in ('.working','.ready','.commit','.discard'):
            group['count'] += 1
            if suffix != '.part':
                group['size'] += max(0, int(entry.get('metadata',{}).get('size',0)))
        if entry.get('resources',{}).get('isSymbolicLink', True):
            group.update(kind='Unexpected item · inspect on iPhone', canDiscard=False)
    return list(groups.values())


def loaded(label):
    return subprocess.run(['/bin/launchctl','print',f'gui/{os.getuid()}/{label}'],
                          capture_output=True,timeout=4).returncode == 0


async def diagnose(phone):
    rows = []
    result = dict(rows=rows, jobs=[], cleanup=False)
    def row(title, ok, detail):
        rows.append(dict(title=title, ok=ok, detail=detail))
    xcode = Path('/Applications/Xcode.app/Contents/Developer/usr/bin/xcodebuild').is_file()
    row('Xcode', xcode, 'Developer tools found' if xcode else 'Install full Xcode in Applications.')
    scanner = loaded('com.danial.iphone-import')
    row('Camera scanner', scanner, 'Login job loaded' if scanner else 'Check the scanner login job.')
    try:
        scan = json.loads((STATE/'last-check.json').read_bytes())
        recent = time.time() - scan['checked'] < 70 and not scan['errors'] and scan['connection'] == 'Network'
    except (OSError, ValueError, KeyError):
        recent = False
    row('Camera access', recent, 'Recent Wi-Fi scan' if recent else 'No recent online scan. Check Finder Wi-Fi sync for imports.')
    agent = loaded(renewal.LABEL)
    row('Auto-renewal', agent, 'Login job loaded' if agent else 'Optional job inactive. See iPhone setup.')
    try:
        status = json.loads(renewal.STATUS.read_bytes())
        end = status['expires']
        result.update(expires=end, renewed=status.get('renewed'), window=end-renewal.WINDOW,
                      checked=status.get('checked'), renewal=status['result'])
        row('Signing profile', end > time.time(), 'Recorded validity' if end > time.time() else 'Profile expired. Renew or reinstall with Xcode.')
    except (OSError, ValueError, KeyError):
        row('Signing profile', False, 'No local baseline. Configure renewal for this receiver.')
    try:
        if not phone.serial:
            raise Unavailable('Configure one paired iPhone.')
        await phone.require_wifi()
        try:
            background = await phone.supports_background()
            row('Wi-Fi & pairing', True, 'Paired iPhone reachable via local network')
            row('Device Hub', True, 'Wireless app inventory available')
            build = phone.receiver_build
            row('iPhone receiver', background, 'Build '+str(build)+(' · Resume supported' if build >= 5 else ' · Update for Resume') if background else 'Install the current receiver in Xcode.')
            if build:
                items = await phone.listing()
                result.update(jobs=pending(items), cleanup=build >= 5)
                row('Receiver inbox', True, 'Accessible · Photos access is verified on save')
        except (Unavailable, OSError, ValueError, KeyError, TimeoutError):
            if not any(r['title'] == 'Device Hub' for r in rows):
                row('Wi-Fi & pairing', False, 'Paired device listed. Live connection not confirmed.')
            row('Receiver access', False, 'Unlock once after restart. Check Developer Mode, Device Hub and the receiver.')
    except (Unavailable, OSError, ValueError, KeyError, TimeoutError) as exc:
        row('Wi-Fi & pairing', False, str(exc) if isinstance(exc,Unavailable) else 'Check Wi-Fi and pairing in Device Hub.')
    return result


@contextmanager
def exclusive():
    with (STATE/'receiver-install.lock').open('a') as install, (STATE/'outgoing.lock').open('a') as send:
        fcntl.flock(install, fcntl.LOCK_SH | fcntl.LOCK_NB)
        fcntl.flock(send, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


async def discard(phone, uid):
    if not valid(uid) or not await phone.supports_background() or phone.receiver_build < 5:
        raise Unavailable('Update the iPhone receiver to use recovery.')
    items = await phone.listing()
    match = next((g for g in pending(items) if g['id']==uid), None)
    if (not match or not match['canDiscard'] or
            (STATE/'outgoing'/(uid+'.published')).exists()):
        raise Unavailable('Transfer changed or published. Check the receipt.')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/'request'
        path.write_text(json.dumps(dict(id=uid, action='discard-staging')))
        await phone.write(path, uid+'.discard', 12)
    await phone.wake()
    for _ in range(8):
        listing = await phone.listing()
        if not any(n.startswith(uid+'.') for n in listing):
            return
        await asyncio.sleep(.6)
    raise Unavailable('Cleanup unconfirmed. Refresh Health and inspect the inbox.')


async def main(args):
    phone = CoreDevice(json.loads((BASE/'device.json').read_bytes())['serial'], RECEIVER, ROOT)
    if args:
        if len(args)!=2 or args[0]!='--discard':
            raise ValueError()
        with exclusive():
            await discard(phone, args[1])
        return dict(removed=args[1])
    return await diagnose(phone)


if __name__=='__main__':
    os.umask(0o077)
    try:
        result = asyncio.run(asyncio.wait_for(main(sys.argv[1:]),timeout=75))
    except Unavailable as exc:
        result = dict(error=str(exc))
    except BlockingIOError:
        result = dict(error='Another transfer or update is active. Try again shortly.')
    except Exception:
        result = dict(error='Diagnostics incomplete. Check the device configuration, Wi-Fi and Xcode.')
    print(json.dumps(result))
