"""Read-only import from two paired iPhone app Documents folders."""
import asyncio
import fcntl
import hashlib
import json
import logging
import os
import shutil
import signal
import re
import sqlite3
import subprocess
import sys
import time
import preview_store as store
import management
from logging.handlers import RotatingFileHandler
from pathlib import Path

from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.house_arrest import HouseArrestService
from pymobiledevice3.usbmux import list_devices

BASE = Path(__file__).resolve().parent
STATE = BASE / 'state'
DEFAULT_ROOT = Path.home() / 'Movies' / 'iPhone'
ROOT = DEFAULT_ROOT
APPS = {'com.MirageLabs.MoviePro': 'MoviePro',
        'com.apple.FinalCutApp.companion': 'Final Cut Camera'}
RESERVE = 15 * 1024**3
CHUNK = 4 * 1024**2
PROBE = '/opt/homebrew/bin/ffprobe'
LOG = logging.getLogger('import')


class SourceChanged(IOError):
    pass


class Paused(Exception):
    pass


def auto_since():
    try:
        value = float((STATE/'auto-since').read_text())
        return value if value > 0 else None
    except (ValueError, OSError):
        return None


def requested(key, info, already):
    if (STATE/('request-'+key)).exists():
        return True
    since = auto_since()
    return not already and since is not None and info['st_birthtime'].timestamp() >= since


def check_running():
    if (STATE / 'paused').exists() or (STATE / 'transfer-hold').exists():
        raise Paused()


def write_json(name, obj):
    tmp = STATE / (name + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False))
    tmp.replace(STATE / name)


def require_network(connection):
    if connection.mux_device.connection_type != 'Network':
        raise ConnectionError('Non-network transport rejected')


def history(db):
    trash = STATE/'trashed.json'
    moved = json.loads(trash.read_text()) if trash.exists() else {}
    matches = dict(db.execute('SELECT source, kind FROM duplicates'))
    rows = []
    for key, app, name, size, duration, transport, imported, original in db.execute(
            'SELECT i.source,app,filename,bytes,duration,transport,imported,d.path '
            'FROM imports i LEFT JOIN destinations d ON i.source=d.source ORDER BY imported DESC'):
        dest = original or str(DEFAULT_ROOT/app/name)
        event = moved.get(dest, {})
        if event.get('moved', 0) < imported:
            event = {}
        rows.append(dict(id=key, app=app, name=name, size=size, seconds=duration,
                         via='Wi-Fi' if transport == 'Network' else transport,
                         time=imported, path=dest, trash=event.get('trash'), duplicate=matches.get(key)))
    previous = STATE/'history.json'
    if not previous.exists() or json.loads(previous.read_text()) != rows:
        write_json('history.json', rows)


def valid(name):
    return (name not in ('', '.', '..') and not name.startswith('.')
            and '/' not in name and '\0' not in name)


async def scan(service, folder='/Documents', depth=0):
    for name in await service.listdir(folder):
        if not valid(name):
            continue
        path = folder + '/' + name
        check_running()
        info = await service.stat(path)
        if info['st_ifmt'] == 'S_IFDIR' and depth < 8:
            async for item in scan(service, path, depth + 1):
                yield item
        elif (info['st_ifmt'] == 'S_IFREG' and info['st_size'] > 0
              and Path(name).suffix.lower() in {'.mov', '.mp4', '.m4v', '.mxf'}):
            yield path, info


def version(info):
    return (info['st_size'], info['st_mtime'].timestamp(), info['st_birthtime'].timestamp())


def key_for(serial, bundle, path, info):
    return hashlib.sha256(json.dumps([serial, bundle, path, version(info)]).encode()).hexdigest()


def verify(path):
    result = subprocess.run([PROBE, '-v', 'error', '-protocol_whitelist', 'file',
        '-select_streams', 'v:0', '-show_entries', 'stream=width,height:format=duration',
        '-of', 'json', str(path)], capture_output=True, timeout=90, check=True)
    data = json.loads(result.stdout)
    if not data.get('streams') or float(data['format']['duration']) <= 0:
        raise ValueError('no complete video stream')
    return float(data['format']['duration'])


def checksum(path, algorithm='sha256'):
    with path.open('rb') as f:
        return hashlib.file_digest(f, algorithm).hexdigest()


async def moviepro_writing(service, path, size):
    # In the observed in-progress MoviePro recording the last atom was an
    # empty "wide" header while the completed MOV had a finalized index.
    if not path.lower().endswith('.mov') or size < 8:
        return False
    handle = await service.fopen(path, 'r')
    try:
        await service.fseek(handle, size - 8)
        return await service.fread(handle, 8) == bytes.fromhex('0000000877696465')
    finally:
        await service.fclose(handle)


async def reuse_preview(service, path, info, key, part):
    """Reuse a complete preview only after checking it against the live source."""
    try:
        source = store.ready(STATE,key,path,info['st_size'])
    except (OSError,ValueError,subprocess.SubprocessError):
        return None
    if not source or part.exists() or part.is_symlink():
        return None
    if shutil.disk_usage(part.parent).free < info['st_size'] + RESERVE:
        raise IOError('low free space')
    try:
        with source.open('rb') as stream, part.open('xb') as out:
            shutil.copyfileobj(stream,out,CHUNK)
            out.flush()
            os.fsync(out.fileno())
    except FileNotFoundError:
        return None
    if (part.stat().st_size!=info['st_size'] or
            checksum(part,'sha1')!=(await service.get_file_hash(path)).hex()):
        part.unlink(missing_ok=True)
        store.discard(STATE,key)
        return None
    if version(await service.stat(path))!=version(info):
        part.unlink(missing_ok=True)
        raise SourceChanged('source changed during cache verification')
    duration = verify(part)
    os.utime(part,(time.time(),info['st_mtime'].timestamp()))
    return checksum(part), duration


def seed_partial(key, part, size):
    """Snapshot a stopped or in-flight prefix. download checks overlap and full hash."""
    if not store.KEY.fullmatch(key) or part.is_symlink() or part.exists():
        return False
    try:
        with store.locked(STATE) as folder:
            source = folder / (key+'.part')
            if source.is_symlink() or not source.is_file():
                return False
            amount = source.stat().st_size
            if not 0 < amount <= size or shutil.disk_usage(part.parent).free < size + RESERVE:
                return False
            stream = source.open('rb')
    except (OSError,ValueError,subprocess.SubprocessError):
        return False
    with stream, part.open('xb') as out:
        while amount:
            check_running()
            chunk = stream.read(min(CHUNK, amount))
            if not chunk:
                break
            out.write(chunk)
            amount -= len(chunk)
        out.flush()
        os.fsync(out.fileno())
    return True


async def acquire(service, path, info, key, part, permitted):
    cached = await reuse_preview(service,path,info,key,part)
    if cached:
        return cached
    seeded = seed_partial(key,part,info['st_size'])
    try:
        return await download(service,path,info,part,permitted)
    except IOError:
        if seeded and not part.exists():
            store.discard(STATE,key)
        raise


def cleanup_previews(keep=None):
    try:
        store.sweep(STATE,keep)
    except (OSError,ValueError,subprocess.SubprocessError):
        LOG.warning('Temporary preview cleanup unavailable')


async def download(service, path, info, part, permitted=lambda: True):
    check_running()
    size, modified, _ = version(info)
    offset = part.stat().st_size if part.exists() else 0
    if offset > size:
        raise IOError('oversize partial')
    if shutil.disk_usage(part.parent).free < size - offset + RESERVE:
        raise IOError('low free space')
    LOG.info('copy %s from %s of %s', path, offset, size)
    handle = await service.fopen(path, 'r')
    try:
        if offset:
            # Check the end of the partial against the source before continuing.
            start = max(0, offset - 65536)
            await service.fseek(handle, start)
            with part.open('rb') as stream:
                stream.seek(start)
                if await service.fread(handle, offset - start) != stream.read():
                    part.unlink()
                    raise IOError('partial mismatch; retry from zero')
        with part.open('ab') as out:
            while offset < size:
                check_running()
                if not permitted():
                    raise Paused()
                if __name__ == '__main__':
                    write_json('progress.json', dict(name=path, done=offset, total=size,
                               app=ACTIVE_APP, updated=time.time()))
                async with asyncio.timeout(45):
                    data = await service.fread(handle, min(CHUNK, size - offset))
                if not data or len(data) > size - offset:
                    raise IOError('unexpected read length')
                if out.write(data) != len(data):
                    raise IOError('short write')
                if __name__ == "__main__":
                    signal.alarm(240)
                offset += len(data)
            out.flush()
            os.fsync(out.fileno())
    finally:
        await service.fclose(handle)
    if version(await service.stat(path)) != version(info):
        part.unlink()
        raise SourceChanged('source changed during transfer')
    # AFC computes a content checksum on the device. Verify the entire local
    # file, including bytes saved in earlier sessions after a disconnect.
    remote = await service.get_file_hash(path)
    if part.stat().st_size != size or checksum(part, 'sha1') != remote.hex():
        part.unlink()
        raise IOError('local verification failed')
    duration = verify(part)
    os.utime(part, (time.time(), modified))
    return checksum(part), duration


def publish(part, directory, name, digest):
    # Link on the same filesystem: the final name is visible only once complete.
    for number in range(10000):
        dest = directory / (name if number == 0 else
            f'{Path(name).stem} ({number}){Path(name).suffix}')
        try:
            os.link(part, dest)
            return dest
        except FileExistsError:
            if not dest.is_symlink() and dest.is_file() and dest.stat().st_size == part.stat().st_size:
                if os.path.samefile(part, dest) or checksum(dest) == digest:
                    return dest
    raise IOError('too many name collisions')


def database():
    db = sqlite3.connect(STATE / 'history.sqlite')
    db.execute('''CREATE TABLE IF NOT EXISTS imports (
        source TEXT PRIMARY KEY, app TEXT, filename TEXT, bytes INTEGER,
        sha256 TEXT, duration REAL, transport TEXT, imported REAL)''')
    db.execute('CREATE TABLE IF NOT EXISTS destinations (source TEXT PRIMARY KEY, path TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS duplicates (source TEXT PRIMARY KEY, kind TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS takes (number INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT UNIQUE)')
    db.execute('CREATE INDEX IF NOT EXISTS content_matches ON imports(bytes,sha256)')
    return db


async def sync_app(phone, serial, bundle, db, catalog=None):
    global ACTIVE_APP
    check_running()
    app = ACTIVE_APP = APPS[bundle]
    options = management.settings(STATE)
    if options['folders'] == '{app}':
        (ROOT / app).mkdir(exist_ok=True)
    async with await HouseArrestService.create(phone, bundle, documents_only=True) as service:
        require_network(service.service)
        transport = service.service.mux_device.connection_type
        pending = []
        async for path, info in scan(service):
            key = key_for(serial, bundle, path, info)
            found = db.execute('SELECT 1 FROM imports WHERE source=?', (key,)).fetchone() is not None
            if catalog is not None:
                catalog.append(dict(id=key, app=app, bundle=bundle, path=path,
                                    name=Path(path).name, size=info['st_size'],
                                    time=info['st_birthtime'].timestamp(), imported=found))
            if requested(key,info,found):
                pending.append((path, info, key, found))
        if not pending:
            return 0
        LOG.info('%s %s: %d pending', transport, app, len(pending))
        if any(time.time()-v['st_mtime'].timestamp() < 30 for _,v,_,_ in pending):
            await asyncio.sleep(8)
        errors = 0
        for path, info, key, found in sorted(pending,key=lambda item:item[1]['st_mtime'],reverse=True):
            part = ROOT / '.incoming' / (key + '.part')
            try:
                def permitted():
                    return requested(key,info,found)
                if not permitted():
                    continue
                current = await service.stat(path)
                if version(current) != version(info) or time.time() - info['st_mtime'].timestamp() < 15:
                    continue
                if app == 'MoviePro' and await moviepro_writing(service, path, current['st_size']):
                    LOG.info('waiting for MoviePro to finish %s', path)
                    continue
                digest, seconds = await acquire(service,path,info,key,part,permitted)
                match = management.verified_copy(db,info['st_size'],digest,checksum)
                check_running()
                if not permitted():
                    raise Paused()
                with db:
                    if match is not None and options['reuse']:
                        target = match
                    else:
                        record = db.execute('SELECT number FROM takes WHERE source=?',(key,)).fetchone()
                        number = record[0] if record else db.execute(
                            'INSERT INTO takes(source) VALUES(?)',(key,)).lastrowid
                        dest, name = management.location(ROOT,options,app,Path(path).name,
                                                         info['st_birthtime'].timestamp(),number)
                        target = publish(part,dest,name,digest)
                    db.execute('DELETE FROM duplicates WHERE source=?',(key,))
                    if match is not None:
                        db.execute('INSERT INTO duplicates VALUES(?,?)',
                                   (key,'Reused copy' if match == target else 'Duplicate'))
                    db.execute('INSERT OR REPLACE INTO imports VALUES (?,?,?,?,?,?,?,?)',
                        (key, app, target.name, info['st_size'], digest, seconds, transport, time.time()))
                    db.execute('INSERT OR REPLACE INTO destinations VALUES (?,?)',(key,str(target)))
                part.unlink()
                (STATE/('request-'+key)).unlink(missing_ok=True)
                if catalog is not None:
                    for clip in catalog:
                        if clip['id'] == key:
                            clip['imported'] = True
                history(db)
                LOG.info('ready %s %s %d bytes %.2fs', transport, target, info['st_size'], seconds)
            except SourceChanged:
                LOG.info('waiting for a stable source %s %s', app, path)
            except Paused:
                raise
            except Exception:
                LOG.exception('failed %s %s', app, path)
                errors += 1
        return errors


async def sync(db):
    serial = json.loads((BASE / 'device.json').read_text())['serial']
    available = {d.connection_type for d in await list_devices() if d.serial == serial}
    kind = 'Network' if 'Network' in available else None
    if not kind:
        return 'offline', 0
    errors = 0
    async with await create_using_usbmux(serial=serial,connection_type='Network',autopair=False) as phone:
        require_network(phone.service)
        if not phone.paired:
            return 'unpaired', 1
        try:
            async with asyncio.timeout(3):
                free = await phone.get_value('com.apple.disk_usage','TotalDataAvailable')
                if type(free) is int and free >= 0:
                    write_json('phone-storage.json',dict(free=free,checked=time.time()))
        except Exception:
            pass  # Optional storage telemetry cannot make a scan fail.
        # Take a snapshot before discovery so a new selection made mid-scan
        # cannot be discarded. Never change a selection to another version.
        previous = {f for f in STATE.glob('request-*')
                    if re.fullmatch(r'request-[0-9a-f]{64}',f.name)}
        catalog = []
        for bundle in APPS:
            try:
                errors += await sync_app(phone, serial, bundle, db, catalog)
            except Paused:
                raise
            except Exception:
                LOG.exception('failed %s %s', kind, APPS[bundle])
                errors += 1
        if not errors:
            available_ids = {clip['id'] for clip in catalog}
            for request in previous:
                if request.name[8:] not in available_ids:
                    request.unlink(missing_ok=True)
                    LOG.info('Removed stale selection after clip disappeared or changed: %s',request.name)
            write_json('clips.json', sorted(catalog, key=lambda c:c['time'], reverse=True))
            cleanup_previews(available_ids)
    return kind, errors


def main():
    os.umask(0o077)
    STATE.mkdir(exist_ok=True)
    with (STATE/'lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        if (STATE/'paused').exists():
            return 0
        handler = RotatingFileHandler(STATE/'import.log',maxBytes=512000,backupCount=2)
        handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
        LOG.addHandler(handler)
        LOG.setLevel(logging.INFO)
        global ROOT
        (STATE/'progress.json').unlink(missing_ok=True)
        write_json('running.json',dict(pid=os.getpid(),started=time.time()))
        try:
            setting = STATE/'destination.txt'
            ROOT = Path(setting.read_text()) if setting.exists() else DEFAULT_ROOT
            if not ROOT.is_absolute() or not ROOT.is_dir():
                raise NotADirectoryError(ROOT)
            (ROOT/'.incoming').mkdir(exist_ok=True)
            if (ROOT/'.incoming').is_symlink():
                raise ValueError('Unsafe staging folder')
            db = database()
            try:
                kind, errors = asyncio.run(sync(db))
                history(db)
            finally:
                db.close()
        except Paused:
            kind, errors = 'paused', 0
        except Exception:
            LOG.exception('import unavailable')
            kind, errors = 'error', 1
        finally:
            LOG.removeHandler(handler)
            handler.close()
            (STATE/'progress.json').unlink(missing_ok=True)
            (STATE/'running.json').unlink(missing_ok=True)
        write_json('last-check.json',dict(connection=kind,errors=errors,checked=time.time()))
        return int(bool(errors))


if __name__ == '__main__':
    # A hung connection must not block the next launchd invocation.
    signal.alarm(240)
    cleanup_previews()
    sys.exit(main())
