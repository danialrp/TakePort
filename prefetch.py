"""One app-owned Wi-Fi reader. Only publish complete, verified local previews."""
import asyncio
import fcntl
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import time

import importer as imp
import management
import preview_store as store


class YieldWork(Exception):
    pass


def order(rows, priority):
    return sorted(rows,key=lambda r:(r['id'] != priority, -r['time']))


class Worker:
    def __init__(self,state,parent):
        self.state, self.parent = state,parent
        self.folder = store.session(state)
        self.status, self.retry = {},{}
        self.last_report = 0
        self.focus = ''
        self.config = management.DEFAULTS.copy()
        self.used = 0
        self.matches = {}

    def alive(self):
        return os.getppid()==self.parent and self.parent!=1

    def value(self, name, fallback):
        try:
            return json.loads((self.state/name).read_text())
        except (ValueError,OSError):
            return fallback

    def priority(self):
        focus = self.value('preview-focus.json',{})
        return focus.get('id','') if focus.get('pid')==self.parent else ''

    def paused(self):
        return ((self.state/'paused').exists() or (self.state/'transfer-hold').exists()
                or (self.state/'clear-cache').exists() or (self.state/'progress.json').exists()
                or any(self.state.glob('request-*')))

    def report(self, force=False):
        if not force and time.monotonic()-self.last_report < 0.25:
            return
        self.last_report = time.monotonic()
        tmp = self.state/'preview-cache.tmp'
        tmp.write_text(json.dumps(dict(pid=os.getpid(),boot=self.folder.name,entries=self.status,used=self.used)))
        tmp.replace(self.state/'preview-cache.json')

    def mark(self,key,phase,done,force=False):
        self.used += done - self.status.get(key,{}).get('done',0)
        self.status[key] = dict(phase=phase,done=done)
        self.report(force)

    def partial_size(self,key):
        part = self.folder/(key+'.part')
        return part.stat().st_size if part.is_file() and not part.is_symlink() else 0

    @staticmethod
    def signature(path):
        stat = path.stat()
        return stat.st_ino, stat.st_size, stat.st_mtime_ns

    def historical_copy(self, path, size):
        history = (self.state/'history.sqlite').resolve()
        db = sqlite3.connect(history.as_uri()+'?mode=ro',uri=True,timeout=1)
        try:
            if db.execute('SELECT 1 FROM imports WHERE bytes=? LIMIT 1',(size,)).fetchone():
                return management.verified_copy(db,size,imp.checksum(path),imp.checksum)
        finally:
            db.close()
        return None

    async def identify(self):
        # Advisory only. Import checks the candidate again before reusing a file.
        rows = self.value('clips.json',[])
        keys = {row['id'] for row in rows}
        self.matches = {k:v for k,v in self.matches.items() if k in keys}
        history = self.state/'history.sqlite'
        if not history.is_file():
            self.matches.clear()
            return
        sizes = {r.get('size') for r in self.value('history.json',[])}
        revision = self.signature(history)
        for row in rows:
            key,size = row['id'],row['size']
            if size not in sizes or self.status.get(key,{}).get('phase') != 'Ready':
                self.matches.pop(key,None)
                continue
            path = store.ready(self.state,key,row['path'],size)
            if not path:
                self.matches.pop(key,None)
                continue
            version = (self.signature(path),revision)
            previous = self.matches.get(key)
            if previous and previous[0] == version:
                candidate = previous[1]
                if not candidate or (candidate.is_file() and not candidate.is_symlink()
                                     and self.signature(candidate) == previous[2]):
                    continue
            self.matches.pop(key,None)
            match = await asyncio.to_thread(self.historical_copy,path,size)
            if version == (self.signature(path),self.signature(history)):
                self.matches[key] = (version,match,self.signature(match) if match else None)
            break

    async def monitor_matches(self):
        while self.alive():
            try:
                if not self.paused():
                    await self.identify()
            except (OSError,ValueError,sqlite3.Error,KeyError):
                self.matches.clear()
            await asyncio.sleep(0.7)

    def next_clip(self):
        try:
            self.config = options = management.settings(self.state)
        except (ValueError,OSError):
            self.status = {}
            self.report(True)
            return None
        rows = self.value('clips.json',[])
        saved = {i['id'] for i in self.value('history.json',[]) if Path(i['path']).is_file()}
        focus = self.priority()
        manual = options['priority']
        allowed = {r['id'] for r in rows} - saved
        if focus != self.focus:
            self.retry.pop(focus,None)
        pinned = {focus} | {p.name[8:] for p in self.state.glob('request-*')}
        limit = options['limit'] * 10**9
        eligible = [r for r in rows if r['id'] in allowed]
        planned = store.plan(eligible,focus,manual,options['count'],limit)
        wanted = {r['id'] for r in planned}
        paused = self.paused() or options['paused']
        offline = self.value('last-check.json',{}).get('connection')!='Network'
        with store.locked(self.state) as folder:
            if self.value('clips.json',[]) != rows:
                return None
            if (self.state/'clips.json').is_file() and store.catalog(self.state)==rows:
                store.prune(folder,allowed | pinned)
            flag = self.state/'clear-cache'
            if flag.exists():
                store.prune(folder,pinned)
                flag.unlink(missing_ok=True)
                self.retry.clear()
            if focus and focus != self.focus:
                for key,path,_,_ in store.inventory(folder):
                    if key==focus:
                        os.utime(path, None)
            self.focus = focus
            self.used = store.trim(folder,limit,pinned | wanted)
            self.status = {}
            candidate = None
            for row in planned + [r for r in eligible if r['id'] not in wanted]:
                key,size = row['id'],row['size']
                if store.ready(self.state,key,row['path'],size):
                    self.status[key] = dict(phase='Ready',done=size,duplicate=bool(self.matches.get(key,(None,None))[1]))
                    continue
                done = self.partial_size(key)
                phase = 'Waiting'
                if paused:
                    phase = 'Paused'
                elif limit and size > limit:
                    phase = 'Over limit'
                elif key not in wanted:
                    phase = 'On demand'
                elif offline:
                    phase = 'Offline'
                elif self.retry.get(key,(0,''))[0]>time.monotonic():
                    phase = self.retry[key][1]
                elif shutil.disk_usage(folder).free < imp.RESERVE + max(0,size-done):
                    phase = 'Low space'
                elif candidate is None:
                    self.used = store.trim(folder,limit,pinned | wanted,(key,size))
                    if limit and self.used + max(0,size-done)>limit:
                        phase = 'Over limit'
                    else:
                        candidate = row
                self.status[key] = dict(phase=phase,done=done)
            # Eviction may have invalidated old Ready rows already visited.
            for row in eligible:
                key = row['id']
                if key not in wanted and self.status[key]['done'] and not store.ready(
                        self.state,key,row['path'],row['size']):
                    self.status[key] = dict(phase='On demand',done=self.partial_size(key))
        self.report(True)
        return candidate

    def check(self,key):
        if (not self.alive() or self.paused() or self.config['paused']
                or management.settings(self.state) != self.config or self.priority()!=self.focus):
            raise YieldWork()
        store.require_current(self.state,key)

    async def copy(self,service,serial,row):
        imp.require_network(service.service)
        key,path,size = row['id'],row['path'],row['size']
        target = self.folder/store.filename(key,path)
        part = self.folder/(key+'.part')
        info = await service.stat(path)
        if (info['st_ifmt']!='S_IFREG' or info['st_size']!=size or size<=0
                or imp.key_for(serial,row['bundle'],path,info)!=key):
            raise ValueError('Changed source')
        if (time.time()-info['st_mtime'].timestamp()<15 or
                (row['app']=='MoviePro' and await imp.moviepro_writing(service,path,size))):
            raise ValueError('Recording')
        self.check(key)
        with store.locked(self.state):
            store.require_current(self.state,key)
            if store.ready(self.state,key,path,size):
                return
            if part.is_symlink() or target.is_symlink():
                raise ValueError('Unsafe cache file')
            if part.exists() and part.stat().st_size>size:
                part.unlink()
            out = part.open('ab')
        with out:
            done = out.tell()
            handle = await service.fopen(path,'r')
            try:
                if done:
                    await service.fseek(handle,done)
                self.mark(key,'Buffering',done,True)
                while done<size:
                    self.check(key)
                    amount = min(imp.CHUNK,size-done)
                    if shutil.disk_usage(self.folder).free < imp.RESERVE+amount:
                        raise YieldWork()
                    async with asyncio.timeout(30):
                        data = await service.fread(handle,amount)
                    if not data or len(data)>amount or out.write(data)!=len(data):
                        raise IOError('Short read or write')
                    done += len(data)
                    self.mark(key,'Buffering',done)
            finally:
                await service.fclose(handle)
        self.mark(key,'Verifying',size,True)
        digest = await asyncio.to_thread(imp.checksum,part,'sha1')
        if (await service.get_file_hash(path)).hex()!=digest:
            part.unlink(missing_ok=True)
            raise ValueError('Checksum mismatch')
        if imp.version(await service.stat(path))!=imp.version(info):
            part.unlink(missing_ok=True)
            raise ValueError('Changed source')
        with store.locked(self.state):
            store.require_current(self.state,key)
            if part.stat().st_size!=size:
                raise IOError('Incomplete')
            part.replace(target)
        self.mark(key,'Ready',size,True)

    async def fetch(self,row):
        bundle,path = row['bundle'],row['path']
        if (imp.APPS.get(bundle)!=row['app'] or not path.startswith('/Documents/')
                or not all(map(imp.valid,path.split('/')[2:]))):
            raise ValueError('Invalid source')
        serial = json.loads((self.state.parent/'device.json').read_text())['serial']
        async with await imp.create_using_usbmux(serial=serial,connection_type='Network',autopair=False) as phone:
            imp.require_network(phone.service)
            if not phone.paired:
                raise ConnectionError()
            async with await imp.HouseArrestService.create(phone,bundle,documents_only=True) as service:
                await self.copy(service,serial,row)

    async def run(self):
        store.sweep(self.state)
        while self.alive():
            row = self.next_clip()
            if row is None:
                await asyncio.sleep(0.7)
                continue
            key = row['id']
            self.mark(key,'Connecting',self.partial_size(key),True)
            try:
                transfer = asyncio.create_task(self.fetch(row))
                try:
                    while not transfer.done():
                        await asyncio.wait({transfer},timeout=1)
                        if time.monotonic()-self.last_report>120:
                            raise TimeoutError('No preview progress')
                    await transfer
                finally:
                    if not transfer.done():
                        transfer.cancel()
                        await asyncio.gather(transfer,return_exceptions=True)
                self.retry.pop(key,None)
            except YieldWork:
                await asyncio.sleep(0.1)
            except Exception as exc:
                self.retry[key] = (time.monotonic()+8,'Retrying')
                print('Preview retry',type(exc).__name__,file=sys.stderr,flush=True)
                await asyncio.sleep(0.5)


async def supervise(worker):
    task = asyncio.create_task(worker.run())
    monitor = asyncio.create_task(worker.monitor_matches())
    while not task.done() and worker.alive():
        await asyncio.sleep(0.5)
    if not task.done():
        task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    finally:
        monitor.cancel()
        await asyncio.gather(monitor,return_exceptions=True)


if __name__=='__main__':
    os.umask(0o077)
    with (imp.STATE/'prefetch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        asyncio.run(supervise(Worker(imp.STATE,int(sys.argv[1]))))
