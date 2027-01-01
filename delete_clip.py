"""One confirmed, immediate iPhone deletion. No queue or automatic retries."""
import asyncio
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import time
import preview_store as store

from importer import (APPS, BASE, STATE, HouseArrestService, create_using_usbmux,
                      key_for, moviepro_writing, require_network, valid, write_json)


class Refused(Exception):
    pass


class Unverified(Exception):
    pass


def selection(rows, key, app, path):
    if not re.fullmatch('[0-9a-f]{64}', key):
        raise Refused()
    found = [row for row in rows if row['id'] == key]
    if len(found) != 1:
        raise Refused()
    clip = found[0]
    bundle = clip['bundle']
    if (bundle not in APPS or app != APPS[bundle] or app != clip['app']
            or clip['path'] != path or not path.startswith('/Documents/')
            or not all(valid(part) for part in path.split('/')[2:])
            or clip['name'] != Path(path).name
            or Path(path).suffix.lower() not in {'.mov', '.mp4', '.m4v', '.mxf'}):
        raise Refused()
    return clip


def check_file(serial, clip, info):
    if (info['st_ifmt'] != 'S_IFREG' or info['st_size'] != clip['size']
            or info['st_size'] <= 0 or time.time()-info['st_mtime'].timestamp() < 15
            or key_for(serial,clip['bundle'],clip['path'],info) != clip['id']):
        raise Refused()


async def remove_exact(service, serial, clip):
    """Read identity from the phone again just before the non-recursive call."""
    require_network(service.service)
    path = clip['path']
    folder = '/Documents'
    for part in path.split('/')[2:-1]:
        folder += '/' + part
        if (await service.stat(folder))['st_ifmt'] != 'S_IFDIR':
            raise Refused()
    check_file(serial,clip,await service.stat(path))
    if (clip['app']=='MoviePro' and
            await moviepro_writing(service,path,clip['size'])):
        raise Refused()
    await asyncio.sleep(0.35)
    check_file(serial,clip,await service.stat(path))
    if (STATE/('request-'+clip['id'])).exists():
        raise Refused()
    try:
        if not await service.rm_single(path,force=False):
            raise Unverified()
        if await service.exists(path) or Path(path).name in await service.listdir(folder):
            raise Unverified()
    except (Exception, asyncio.CancelledError) as exc:
        raise Unverified() from exc


async def execute(key, app, path):
    rows = json.loads((STATE/'clips.json').read_text())
    clip = selection(rows,key,app,path)
    serial = json.loads((BASE/'device.json').read_text())['serial']
    if (STATE/('request-'+key)).exists():
        raise Refused()
    async with await create_using_usbmux(serial=serial, connection_type='Network', autopair=False) as phone:
        require_network(phone.service)
        if not phone.paired:
            raise Refused()
        async with await HouseArrestService.create(phone, clip['bundle'], documents_only=True) as service:
            await remove_exact(service, serial, clip)
            try:
                try:
                    write_json('clips.json',[row for row in rows if row['id'] != key])
                finally:
                    store.discard(STATE,key)
            except Exception as exc:
                raise Unverified() from exc


def main(args):
    os.umask(0o077)
    if len(args)!=4 or args[0]!='--confirmed-iphone-delete':
        return 2
    with (STATE/'lock').open('a') as lock:
        # A normal scan may already hold the same lock. Never enqueue for later.
        deadline=time.monotonic()+5
        while True:
            try:
                fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic()>=deadline or (STATE/'progress.json').exists():
                    return 3
                time.sleep(0.15)
        try:
            asyncio.run(asyncio.wait_for(execute(*args[1:]),timeout=22))
        except Refused:
            return 2
        except Unverified:
            return 4
        except Exception:
            return 5
    return 0


if __name__=='__main__':
    sys.exit(main(sys.argv[1:]))
