"""One explicit exchange with the paired TakePort Files folder over Network AFC."""
import asyncio
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import time
import unicodedata
from uuid import UUID, uuid4

from coredevice_send import CoreDevice
import importer as imp
from send_photos import RECEIVER

ROOT = '/Documents/Shared'
MARK = ROOT + '/.takeport-v2'
BLOCK = 2 * 1024**2


class Problem(Exception):
    pass


def name_ok(name):
    return (isinstance(name, str) and imp.valid(name) and len(name.encode()) <= 255
            and not any(c in '\\:' or unicodedata.category(c) in ("Cc","Cf") for c in name))


def destination(state):
    config = state/'destination.txt'
    base = Path(config.read_text()) if config.exists() else imp.DEFAULT_ROOT
    if not base.is_absolute() or not base.is_dir():
        raise Problem('The Mac import destination is unavailable.')
    root = base/'Shared'
    root.mkdir(exist_ok=True, mode=0o700)
    if root.is_symlink() or not root.is_dir():
        raise Problem('Choose a regular Mac folder.')
    return root


def alternate(name, n):
    if not n:
        return name
    suffix = Path(name).suffix
    stem = Path(name).stem
    tag = f' ({n})' + suffix
    while stem and len((stem+tag).encode()) > 255:
        stem = stem[:-1]
    if not stem or not name_ok(stem+tag):
        raise Problem('Rename the file with a shorter name.')
    return stem+tag


def emit(phase, **data):
    print(json.dumps(dict(phase=phase,**data)),flush=True)


def signature(info):
    return (info.st_ino, info.st_size, info.st_mtime_ns)


class Exchange:
    def __init__(self, service, state, report=emit):
        self.afc, self.state, self.report = service, state, report
        self.last = 0
        self.wake = None

    def check(self, key=''):
        imp.require_network(self.afc.service)
        if key and ((self.state/'transfer-hold').exists() or
                    (self.state/('file-pause-'+key)).exists()):
            raise Problem('Paused. Resume to continue.')

    def progress(self, done, total):
        now = time.monotonic()
        if now-self.last > .15 or done == total:
            self.report('progress',done=done,total=total)
            self.last = now

    async def verify_folder(self):
        self.check()
        if not await self.afc.exists(ROOT) or (await self.afc.stat(ROOT))['st_ifmt'] != 'S_IFDIR':
            raise Problem('Install and open TakePort 2.0 on iPhone once.')
        if not await self.afc.exists(MARK):
            raise Problem('Open TakePort on iPhone to initialize Shared.')
        flag = await self.afc.stat(MARK)
        if (flag['st_ifmt'] != 'S_IFREG' or flag['st_size'] != 10 or
                await self.afc.get_file_contents(MARK) != b'TakePort 2'):
            raise Problem('Unexpected Shared folder marker.')

    async def scan(self):
        rows = []
        for name in await self.afc.listdir(ROOT):
            if not name_ok(name):
                continue
            self.check()
            info = await self.afc.stat(ROOT+'/'+name)
            if info['st_ifmt'] == 'S_IFREG':
                rows.append(dict(name=name,size=info['st_size'],modified=info['st_mtime'].timestamp()))
        return sorted(rows,key=lambda r:-r['modified'])

    async def upload(self, job):
        source=Path(job['path'])
        key=job['id']
        if not source.is_absolute() or source.name != job['name']:
            raise Problem('Select the original Mac file again.')
        stage=ROOT+'/.tp-'+key+'.partial'
        with os.fdopen(os.open(source,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as stream:
            before=os.fstat(stream.fileno())
            if (not stat.S_ISREG(before.st_mode) or before.st_size != job['size'] or
                    before.st_ino != job['inode'] or abs(before.st_mtime-job['modified']) > .00001):
                raise Problem('The Mac file changed. Remove it and add it again.')
            digest=hashlib.sha1()
            sha=hashlib.sha256()
            base=stage.removesuffix('.partial')
            request,receipt=base+'.publish',base+'.receipt'
            submitted=await self.afc.exists(request) or await self.afc.exists(receipt)
            offset=0
            exists=await self.afc.exists(stage)
            if submitted:
                offset=before.st_size
            elif exists:
                meta=await self.afc.stat(stage)
                if meta['st_ifmt']!='S_IFREG' or meta['st_size']>before.st_size:
                    raise Problem('Unexpected partial. Remove the job and add the file again.')
                offset=meta['st_size']
            while stream.tell()<offset:
                self.check(key)
                data=stream.read(min(BLOCK,offset-stream.tell()))
                if not data:
                    raise Problem('Source changed.')
                digest.update(data)
                sha.update(data)
            if exists and not submitted and digest.digest()!=await self.afc.get_file_hash(stage):
                raise Problem('Partial file changed. Remove the job and add the file again.')
            self.check(key)
            self.progress(offset,before.st_size)
            if not submitted and (not exists or offset<before.st_size):
                handle=await self.afc.fopen(stage,'a' if exists else 'w')
                try:
                    while offset < before.st_size:
                        self.check(key)
                        data=stream.read(min(BLOCK,before.st_size-offset))
                        if not data:
                            raise Problem('The source file changed.')
                        await self.afc.fwrite(handle,data)
                        digest.update(data)
                        sha.update(data)
                        offset += len(data)
                        self.progress(offset,before.st_size)
                finally:
                    await self.afc.fclose(handle)
            self.check(key)
            if signature(before)!=signature(source.lstat()) or signature(before)!=signature(os.fstat(stream.fileno())):
                raise Problem('The Mac file changed. Remove it and add it again.')
            manifest=dict(id=key,size=offset,sha256=sha.hexdigest())
            if not submitted:
                meta=await self.afc.stat(stage)
                if (meta['st_ifmt']!='S_IFREG' or meta['st_size']!=offset or
                        await self.afc.get_file_hash(stage)!=digest.digest()):
                    raise Problem('File verification failed. Check the original.')
                temp=base+'.'+uuid4().hex+'.tmp'
                self.check(key)
                await self.afc.set_file_contents(temp,json.dumps(dict(manifest,name=source.name)).encode())
                await self.afc.rename(temp,request)
            if self.wake and not await self.afc.exists(receipt):
                try:
                    await self.wake()
                except Exception:
                    pass  # The foreground receiver can still handle the request.
            for _ in range(80):
                self.check(key)
                if await self.afc.exists(receipt):
                    meta=await self.afc.stat(receipt)
                    if meta['st_ifmt']!='S_IFREG' or meta['st_size']>4096:
                        break
                    result=json.loads(await self.afc.get_file_contents(receipt))
                    name=result.pop('name',None)
                    if manifest!=result or not name_ok(name):
                        break
                    path=ROOT+'/'+name
                    final=await self.afc.stat(path)
                    if (final['st_ifmt']!='S_IFREG' or final['st_size']!=offset or
                            await self.afc.get_file_hash(path)!=digest.digest()):
                        break
                    if signature(before)!=signature(source.lstat()):
                        raise Problem('The original changed during publication. Check Shared before retrying.')
                    return name
                await asyncio.sleep(.25)
            raise Problem('Waiting for confirmation. Open TakePort on iPhone, then Resume.')

    async def download(self, job):
        key=job['id']
        remote=ROOT+'/'+job['name']
        before=await self.afc.stat(remote)
        size=before['st_size']
        if (before['st_ifmt']!='S_IFREG' or size!=job['size'] or
                abs(before['st_mtime'].timestamp()-job['modified'])>.00001):
            raise Problem('This item changed. Refresh and select it again.')
        root=destination(self.state)
        stage=root/('.tp-'+key+'.partial')
        if stage.is_symlink() or (stage.exists() and not stage.is_file()):
            raise Problem('Unsafe partial file.')
        digest=hashlib.sha1()
        with os.fdopen(os.open(stage,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600),'r+b') as out:
            meta=os.fstat(out.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_nlink!=1 or meta.st_size>size:
                raise Problem('Invalid local partial file.')
            offset=meta.st_size
            if shutil.disk_usage(root).free < size-offset+imp.RESERVE:
                raise Problem('Free space on the Mac and resume.')
            if offset:
                for data in iter(lambda:out.read(BLOCK),b''):
                    self.check(key)
                    digest.update(data)
                if digest.digest()!=await self.afc.get_file_hash_range(remote,0,offset):
                    out.seek(0)
                    out.truncate()
                    raise Problem('Partial mismatch. Resume to start over.')
            handle=await self.afc.fopen(remote,'r')
            try:
                if offset:
                    await self.afc.fseek(handle,offset)
                self.progress(offset,size)
                while offset<size:
                    self.check(key)
                    data=await self.afc.fread(handle,min(BLOCK,size-offset))
                    if not data or len(data)>size-offset or out.write(data)!=len(data):
                        raise Problem('Partial read. Resume to continue.')
                    digest.update(data)
                    offset+=len(data)
                    self.progress(offset,size)
                out.flush()
                os.fsync(out.fileno())
            finally:
                await self.afc.fclose(handle)
            self.check(key)
            if (digest.digest()!=await self.afc.get_file_hash(remote)
                    or imp.version(before)!=imp.version(await self.afc.stat(remote))
                    or stage.lstat().st_ino!=meta.st_ino or imp.checksum(stage,'sha1')!=digest.hexdigest()):
                raise Problem('Source changed or verification failed. Refresh Files.')
        sha=imp.checksum(stage)
        for n in range(10000):
            self.check(key)
            target=root/alternate(job['name'],n)
            try:
                os.link(stage,target)
            except FileExistsError:
                if target.is_symlink() or not target.is_file() or target.stat().st_size!=size or imp.checksum(target)!=sha:
                    continue
            stage.unlink()
            return str(target)
        raise Problem('Too many files with the same name.')

    async def perform(self,job):
        await self.verify_folder()
        if job['action']=='list':
            self.report('list',items=await self.scan())
            return
        if (job['action'] not in ('send','get') or not name_ok(job['name']) or
                str(UUID(job['id'])).upper()!=job['id'] or type(job['size']) is not int or job['size']<0):
            raise Problem('Invalid file request.')
        self.check(job['id'])
        output = await (self.upload(job) if job['action']=='send' else self.download(job))
        self.report('complete',location=output,done=job['size'])


async def run(job):
    serial=json.loads((imp.BASE/'device.json').read_text())['serial']
    if (not serial or hashlib.sha256(serial.encode()).hexdigest()!=job['destination']):
        raise Problem('Configured phone changed. Reopen TakePort.')
    devices=[d.connection_type for d in await imp.list_devices() if d.serial==serial]
    if not devices or set(devices)!={'Network'}:
        raise Problem('Disconnect the cable and connect the paired iPhone over Wi-Fi.')
    async with await imp.create_using_usbmux(serial=serial,connection_type='Network',autopair=False) as phone:
        imp.require_network(phone.service)
        if not phone.paired or phone.service.mux_device.serial!=serial:
            raise Problem('Check pairing in Finder.')
        async with await imp.HouseArrestService.create(phone,RECEIVER,documents_only=True) as service:
            exchange=Exchange(service,imp.STATE)
            exchange.wake=CoreDevice(serial,RECEIVER,ROOT).wake
            await exchange.perform(job)


def main():
    os.umask(0o077)
    try:
        job=json.loads(sys.stdin.readline())
        with (imp.STATE/'receiver-install.lock').open('a') as install, (imp.STATE/'outgoing.lock').open('a') as transfer:
            fcntl.flock(install,fcntl.LOCK_SH|fcntl.LOCK_NB)
            fcntl.flock(transfer,fcntl.LOCK_EX|fcntl.LOCK_NB)
            asyncio.run(asyncio.wait_for(run(job),timeout=7200))
    except Problem as exc:
        emit('blocked',message=str(exc))
    except BlockingIOError:
        emit('blocked',message='Another transfer or installation is running. Try again shortly.')
    except Exception:
        emit('blocked',message='Check Wi-Fi and free space. Unlock the paired iPhone and open TakePort 2.0.')

if __name__=='__main__':
    main()
