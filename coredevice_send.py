"""Paired Wi-Fi sender with explicit background wake for TakePort iOS 1.3 and later."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import time

import importer as imp


class Unavailable(Exception):
    pass


class CoreDevice:
    def __init__(self, serial, bundle, root):
        self.serial = serial
        self.bundle = bundle
        self.root = root.lstrip('/')

    async def command(self, *args, timeout=12):
        env = os.environ.copy()
        env['DEVELOPER_DIR'] = '/Applications/Xcode.app/Contents/Developer'
        proc = await asyncio.create_subprocess_exec(
            '/usr/bin/xcrun', 'devicectl', *args[:2], '--timeout', str(timeout), '--json-output', '-', *args[2:],
            env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout + 3)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        if proc.returncode:
            raise Unavailable('Wi-Fi file service unavailable. Unlock iPhone and open TakePort.')
        return json.loads(stdout)['result']

    async def require_wifi(self):
        if not self.serial or any(d.serial == self.serial and d.connection_type != 'Network'
                                  for d in await imp.list_devices()):
            raise Unavailable('Wireless path unavailable. Disconnect the iPhone cable.')
        phones = (await self.command('list', 'devices', timeout=6))['devices']
        matches = [d for d in phones if d.get('hardwareProperties', {}).get('udid') == self.serial]
        if len(matches) != 1:
            raise Unavailable('Unlock the paired iPhone and connect to the same Wi-Fi.')
        conn = matches[0].get('connectionProperties', {})
        if conn.get('transportType') != 'localNetwork' or conn.get('pairingState') != 'paired':
            raise Unavailable('The paired iPhone is not available over Wi-Fi.')

    async def supports_background(self):
        await self.require_wifi()
        data = await self.command('device', 'info', 'apps', '--device', self.serial,
                                  '--bundle-id', self.bundle)
        apps = [a for a in data['apps'] if a.get('bundleIdentifier') == self.bundle]
        return len(apps) == 1 and int(apps[0]['bundleVersion']) >= 4

    async def wake(self):
        await self.require_wifi()
        # devicectl treats everything after the bundle ID as arguments to the app.
        # Supply its own options before that positional argument.
        await self.command('device', 'process', 'launch', '--device', self.serial,
                           '--no-activate', '--background-content-fetching-enabled',
                           self.bundle, timeout=20)

    async def files(self, action, kind, *args, timeout=12):
        await self.require_wifi()
        return await self.command('device', action, kind, '--device', self.serial,
                                  '--domain-type', 'appDataContainer', '--domain-identifier', self.bundle,
                                  *args, timeout=timeout)

    async def listing(self):
        result = await self.files('info', 'files', '--subdirectory', self.root, '--no-recurse')
        return {f['name']: f for f in result['files']}

    async def read_json(self, name, listing):
        f = listing[name]
        if (f['resources']['isSymbolicLink'] or f['resources']['isDirectory']
                or not 0 < int(f['metadata']['size']) <= 4096):
            raise Unavailable('Invalid iPhone status file.')
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'status.json'
            await self.files('copy', 'from', '--source', self.root + '/' + name, '--destination', str(out))
            if out.stat().st_size > 4096:
                raise Unavailable('Unexpected iPhone reply.')
            return json.loads(out.read_bytes())

    async def write(self, source, name, timeout):
        await self.files('copy', 'to', '--source', str(source), '--destination',
                         self.root + '/' + name, timeout=timeout)


def fingerprint(path, job):
    digest = hashlib.sha256()
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
        info = os.fstat(f.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_ino != job['inode']
                or info.st_size != job['size'] or abs(info.st_mtime-job['modified']) > 0.00001):
            raise Unavailable('Source changed. Remove it and add it again.')
        for data in iter(lambda: f.read(2 * 1024**2), b''):
            digest.update(data)
    return info, digest.hexdigest()


async def send_wifi(phone, job, path, ext, emit, wait=180, *, background=False):
    uid = job['id']
    reply, commit, payload = uid+'.json', uid+'.commit', uid+'.payload'
    published = bool(job.get('check'))
    try:
        listing = await phone.listing()
        if not published:
            if any(uid+suffix in listing for suffix in ('.working','.ready','.json','.commit','.part','.payload')):
                emit('unknown',message='Transfer already exists. Check iPhone before resending.')
                return
            if not background:
                if 'receiver.json' not in listing:
                    raise Unavailable('Open TakePort on iPhone or update to 1.3 for locked delivery.')
                heartbeat = await phone.read_json('receiver.json', listing)
                if heartbeat.get('version') != 1 or abs(time.time() - heartbeat['time']) > 12:
                    raise Unavailable('Open TakePort on iPhone or check the Device Hub connection.')
                if heartbeat.get('direct') is not True:
                    raise Unavailable('Update TakePort on iPhone to 1.3.')
            before, digest = await asyncio.to_thread(fingerprint, path, job)
            emit('sending', 0)
            await phone.write(path, payload, 1800)
            now = path.lstat()
            if (before.st_ino, before.st_size, before.st_mtime_ns) != (now.st_ino, now.st_size, now.st_mtime_ns):
                raise Unavailable('Source changed while sending. Check the original.')
            listing = await phone.listing()
            if int(listing[payload]['metadata']['size']) != job['size']:
                raise Unavailable('Incomplete Wi-Fi transfer. Check iPhone storage.')
            meta = dict(id=uid, name=path.name, size=job['size'], ext=ext, sha256=digest)
            if background:
                meta['delivery'] = 'background-v1'
            with tempfile.TemporaryDirectory() as tmp:
                manifest = Path(tmp)/'manifest.json'
                manifest.write_text(json.dumps(meta))
                published = True
                emit('saving', job['size'])
                await phone.write(manifest, commit, 15)
            if background:
                try:
                    await phone.wake()
                except (Unavailable, TimeoutError):
                    # A lost launch response can still mean a successful save.
                    wait = min(wait, 8)
            listing = await phone.listing()
        end = time.monotonic() + wait
        while reply not in listing and not job.get('check') and time.monotonic() < end:
            await asyncio.sleep(0.7)
            listing = await phone.listing()
        if reply in listing:
            result = await phone.read_json(reply, listing)
            if result.get('id') == uid:
                if result.get('status') == 'saved':
                    emit('saved',job['size'])
                    return
                if result.get('status') == 'failed':
                    emit('failed',message='iPhone rejected the file. Check Photos access, format and free space.')
                    return
    except Exception as exc:
        if not published:
            emit('blocked',message=str(exc) if isinstance(exc,Unavailable) else 'Check iPhone Wi-Fi and TakePort.')
            return
    emit('unknown',message='Save not confirmed. Open TakePort on iPhone and click Check.')
