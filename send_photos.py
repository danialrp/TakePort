"""Send one explicit Mac selection to the native TakePort iOS inbox."""
import asyncio
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import time
from uuid import UUID

import importer as imp
from management import Receipts
from pymobiledevice3.exceptions import AppNotInstalledError

RECEIVER = 'com.danial.takeport.receiver'
ROOT = '/Documents/TakePortInbox'
FORMATS = {'jpg', 'jpeg', 'png', 'heic', 'heif', 'gif', 'mov', 'mp4', 'm4v'}
BLOCK = 2 * 1024**2


class Refused(Exception):
    pass


def report(phase, done=0, message=''):
    print(json.dumps(dict(phase=phase, done=done, message=message)), flush=True)


def validate(job):
    if str(UUID(job['id'])).upper() != job['id']:
        raise ValueError('Invalid transfer ID')
    path = Path(job['path'])
    ext = path.suffix[1:].lower()
    if (not path.is_absolute() or ext not in FORMATS or job['size'] <= 0
            or any(c in path.name for c in '\\:\x00\r\n') or path.name.startswith('.')):
        raise Refused('Choose a supported photo or video.')
    return path, ext


async def small_json(service, path):
    info = await service.stat(path)
    if info['st_ifmt'] != 'S_IFREG' or not 0 < info['st_size'] <= 4096:
        raise ValueError('Invalid reply')
    data = json.loads(await service.get_file_contents(path))
    if not isinstance(data, dict):
        raise ValueError('Invalid reply')
    return data


async def stream(service, job, path, target, emit, offset=0):
    size = job['size']
    digest = hashlib.sha256()
    done = 0
    tick = 0
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as src:
        original = os.fstat(src.fileno())
        if (not stat.S_ISREG(original.st_mode) or original.st_size != size
                or abs(original.st_mtime - job['modified']) > 0.00001
                or original.st_ino != job['inode']):
            raise Refused('File changed. Remove it and add it again.')
        if offset:
            # AFC supplies SHA-1 for prefix comparison. The receiver also verifies
            # the complete file with SHA-256 before a Photos transaction.
            prefix = hashlib.sha1()
            while done < offset:
                chunk = src.read(min(BLOCK, offset - done))
                if not chunk:
                    raise Refused('File changed while preparing to resume.')
                digest.update(chunk)
                prefix.update(chunk)
                done += len(chunk)
            if prefix.digest() != await service.get_file_hash(target):
                raise Refused('Partial copy differs. Remove this row and add the file again.')
            emit('sending', done)
        handle = await service.fopen(target, 'a' if offset else 'w')
        try:
            while done < size:
                chunk = src.read(min(BLOCK, size - done))
                if not chunk:
                    raise Refused('File changed during transfer.')
                await asyncio.wait_for(service.fwrite(handle, chunk), 45)
                digest.update(chunk)
                done += len(chunk)
                if time.monotonic() - tick >= 0.15 or done == size:
                    emit('sending', done)
                    tick = time.monotonic()
        finally:
            await service.fclose(handle)
        if os.fstat(src.fileno()).st_mtime_ns != original.st_mtime_ns or src.read(1):
            raise Refused('File changed during transfer.')
    if (await service.stat(target))['st_size'] != size:
        raise Refused('Incomplete transfer. Check iPhone storage.')
    return digest.hexdigest()


async def receipt(service, job, emit, wait):
    result = f"{ROOT}/{job['id']}.json"
    deadline = time.monotonic() + wait
    while True:
        if await service.exists(result):
            reply = await small_json(service, result)
            if reply.get('id') != job['id']:
                raise ValueError('Different receipt')
            if reply.get('status') == 'saved':
                emit('saved', job['size'])
                return
            if reply.get('status') == 'failed':
                emit('failed', message='iPhone rejected the file. Check format, space and Photos access.')
                return
            raise ValueError('Unknown receipt')
        if time.monotonic() >= deadline:
            emit('unknown', message='Open TakePort on iPhone, then check again.')
            return
        await asyncio.sleep(0.7)


async def transfer(service, job, emit, wait=180):
    imp.require_network(service.service)
    path, ext = validate(job)
    stem = f"{ROOT}/{job['id']}"
    stage = stem + '.part'
    target = stage + '/media.' + ext
    manifest = stage + '/manifest.json'
    if job.get('check'):
        return await receipt(service, job, emit, 0)
    ready = ROOT + '/receiver.json'
    if not await service.exists(ready):
        raise Refused('Open TakePort on iPhone or connect through Xcode Device Hub.')
    heartbeat = await small_json(service, ready)
    if heartbeat.get('version') != 1 or abs(time.time() - heartbeat['time']) > 12:
        raise Refused('Open TakePort on iPhone or check the Device Hub connection.')
    for suffix in ('.ready', '.working', '.json'):
        if await service.exists(stem + suffix):
            raise Refused('Transfer already exists. Check iPhone before sending again.')
    resume = await service.exists(stage)
    offset = 0
    has_manifest = False
    if resume:
        if (await service.stat(stage))['st_ifmt'] != 'S_IFDIR':
            raise Refused('Unexpected staging item. Check TakePort on iPhone.')
        contents = set(await service.listdir(stage))
        if contents - {'media.' + ext, 'manifest.json'}:
            raise Refused('Unexpected staging contents. Check TakePort on iPhone.')
        if 'media.' + ext in contents:
            info = await service.stat(target)
            offset = info['st_size']
            if info['st_ifmt'] != 'S_IFREG' or not 0 <= offset <= job['size']:
                raise Refused('Invalid partial copy. Check TakePort on iPhone.')
        has_manifest = 'manifest.json' in contents
        if has_manifest and offset != job['size']:
            raise Refused('Incomplete staging metadata. Check TakePort on iPhone.')
    else:
        remember_route(job, 'afc')
        await service.makedirs(stage)
    try:
        digest = await stream(service, job, path, target, emit, offset)
        if '_verified' in job and digest != job['_verified'][1]:
            raise Refused('File changed during upload. Check the original.')
        meta = dict(id=job['id'], name=path.name, size=job['size'], ext=ext, sha256=digest)
        if has_manifest:
            if await small_json(service, manifest) != meta:
                raise Refused('Staging metadata differs. Check TakePort on iPhone.')
        else:
            await service.set_file_contents(manifest, json.dumps(meta).encode())
    except BaseException:
        # Retain an interrupted nonempty upload for this queue's explicit retry.
        # Never overwrite or clean up an unknown partial or a published job.
        if not resume:
            try:
                if await asyncio.wait_for(service.exists(target), 2):
                    if (await asyncio.wait_for(service.stat(target), 2))['st_size'] == 0:
                        await asyncio.wait_for(service.rm_single(target, force=False), 2)
                await asyncio.wait_for(service.rm_single(stage, force=False), 2)
            except Exception:
                pass
        raise
    # From here a lost reply may mean Photos already committed. Only check status.
    emit('saving', job['size'])
    try:
        await service.rename(stage, stem + '.ready')
        await receipt(service, job, emit, wait)
    except Exception:
        emit('unknown', message='Save not confirmed. Check iPhone before resending.')


def remember_route(job, route):
    if not job.get('durable') or job.get('check'):
        return
    path = imp.BASE / 'state' / 'outgoing' / (job['id'] + '.route')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        tmp = path.with_suffix('.route.tmp')
        tmp.write_text(route)
        tmp.replace(path)
    elif path.read_text() != route:
        raise Refused('Reconnect the original transfer service.')


async def run(job, emit=report, extend=None):
    path, ext = validate(job)
    serial = json.loads((imp.BASE / 'device.json').read_text())['serial']
    devices = await imp.list_devices()
    if not serial:
        raise Refused('Configure the paired iPhone first.')
    transports = {d.connection_type for d in devices if d.serial == serial}
    from coredevice_send import CoreDevice, Unavailable, send_wifi
    direct = CoreDevice(serial, RECEIVER, ROOT)
    route = imp.BASE / 'state' / 'outgoing' / (job['id'] + '.route')
    if (job.get('durable') and job.get('check') and route.is_file()
            and route.read_text() == 'device'):
        # A receipt read needs no inventory, wake, source file or upload.
        if transports - {'Network'}:
            raise Refused('Disconnect the iPhone cable to check over Wi-Fi.')
        return await send_wifi(direct, job, path, ext, emit)
    background = False
    if job.get('background') is True:
        if transports - {'Network'}:
            raise Refused('Disconnect the iPhone cable to send over Wi-Fi.')
        try:
            background = await direct.supports_background()
        except (Unavailable, OSError, TimeoutError, KeyError, TypeError, ValueError):
            # No writes yet. Existing foreground sessions remain a safe fallback.
            pass
    if job.get('durable') and not job.get('check'):
        selected = 'device' if background or 'Network' not in transports else 'afc'
        if route.exists():
            previous = route.read_text()
            if previous == 'afc' and 'Network' in transports:
                background = False
            elif previous != selected:
                raise Refused('Reconnect the original wireless service or inspect Recovery in Health.')
    if background or 'Network' not in transports:
        if transports and not background:
            raise Refused('Unlock the paired iPhone and connect to the same Wi-Fi.')
        if extend:
            extend(1900)
        def direct_event(phase, done=0, message=''):
            if phase == 'sending':
                remember_route(job, 'device')
            emit(phase, done, message)
            if extend and phase == 'sending':
                extend(1870)
        return await send_wifi(direct, job, path, ext, direct_event, background=background)
    async with await imp.create_using_usbmux(serial=serial, connection_type='Network', autopair=False) as phone:
        imp.require_network(phone.service)
        if not phone.paired or phone.service.mux_device.serial != serial:
            raise Refused('Check the iPhone pairing in Finder.')
        async with await imp.HouseArrestService.create(phone, RECEIVER, documents_only=True) as service:
            if service.service.mux_device.serial != serial:
                raise Refused('Unexpected iPhone.')
            await transfer(service, job, emit)


def main():
    durable = False
    checking = False
    published = False
    finished = False
    receipts = Receipts(imp.BASE)

    def event(phase, done=0, message=''):
        nonlocal published, finished
        if finished:
            return
        finished = phase in ('saved', 'failed', 'unknown', 'blocked', 'duplicate')
        if durable and phase=='saved' and job.get('detectDuplicates'):
            try:
                receipts.confirm(job['id'])
            except Exception:
                message = 'Saved. Local duplicate history could not be updated.'
        if durable and phase in ('sending','saving') and (
                (journal / (job['id'] + '.pause')).exists() or (imp.STATE/'transfer-hold').exists()):
            raise Refused('Paused. Resume from the last completed block.')
        if phase == 'saving' and durable:
            # Commit fence must precede either publication operation, even if
            # the GUI is killed before consuming the progress event.
            with fence.open('xb') as stream:
                stream.write(b'check only')
                stream.flush()
                os.fsync(stream.fileno())
        published |= phase == 'saving'
        report(phase, done, message)

    async def supervised(job):
        # Bound a stalled handshake or AFC operation without a fixed file-size limit.
        loop = asyncio.get_running_loop()
        async with asyncio.timeout(45) as timeout:
            def progress(phase, done=0, message=''):
                timeout.reschedule(loop.time() + (200 if phase == 'saving' else 60))
                event(phase, done, message)
            await run(job, progress, lambda seconds: timeout.reschedule(loop.time() + seconds))

    try:
        job = json.loads(sys.stdin.readline())
        job.pop('_verified',None)
        checking = job.get('check', False)
        durable = job.get('durable') is True
        if durable:
            validate(job)
            journal = imp.BASE / 'state' / 'outgoing'
            journal.mkdir(mode=0o700, parents=True, exist_ok=True)
            fence = journal / (job['id'] + '.published')
            if not checking and fence.exists():
                event('unknown', message='Previously published. Check the receipt instead.')
                return
        imp.STATE.mkdir(mode=0o700, exist_ok=True)
        with (imp.STATE / 'receiver-install.lock').open('a') as lock, (imp.STATE / 'outgoing.lock').open('a') as outgoing:
            try:
                fcntl.flock(outgoing, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Refused('Another transfer is active. Try again shortly.')
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Refused('Updating TakePort on iPhone. Try again shortly.')
            if durable and not checking:
                if (imp.STATE/'transfer-hold').exists():
                    raise Refused('Transfers paused. Resume from the menu bar.')
                if job.get('detectDuplicates') is True:
                    from coredevice_send import fingerprint
                    job['_verified'] = fingerprint(Path(job['path']),job)
                    if not receipts.prepare(job,job['_verified'][1]):
                        event('duplicate',message='Previously saved to Photos. Choose Send Again for another copy.')
                        return
                    if (imp.STATE/'transfer-hold').exists():
                        raise Refused('Transfers paused. Resume from the menu bar.')
            asyncio.run(supervised(job))
        return
    except Refused as exc:
        message = str(exc)
    except AppNotInstalledError:
        message = 'Install TakePort on the paired iPhone first.'
    except Exception:
        message = 'Check Wi-Fi, TakePort on iPhone, the source file and available space.'
    event('unknown' if checking or published else 'blocked', message=message)


if __name__ == '__main__':
    main()
