"""One short-lived, loopback-only video stream. No media is written to disk."""
import asyncio
from collections import OrderedDict
import json
import os
import re
import secrets
import sys
import time
from importer import (APPS, BASE, STATE, create_using_usbmux, HouseArrestService,
                      key_for, require_network, valid, write_json)


def bounds(value, size):
    if value is None:
        return 0, size-1
    m = re.fullmatch(r'bytes=([0-9]*)-([0-9]*)', value)
    if not m or not any(m.groups()):
        raise ValueError
    a,b = m.groups()
    lo = int(a) if a else max(0,size-int(b))
    hi = min(size-1,int(b)) if b and a else size-1
    if not 0 <= lo <= hi < size:
        raise ValueError
    return lo,hi


class BlockCache:
    """Fixed-size shared memory window. Never writes a movie to the Mac."""
    block = 256 * 1024
    max_blocks = 640

    def __init__(self, service, path, size):
        self.service, self.path, self.size = service, path, size
        self.blocks = OrderedDict()
        self.lock = asyncio.Lock()
        self.handle = None
        self.position = None
        self.hits = self.reads = 0

    async def close(self):
        async with self.lock:
            if self.handle is not None:
                handle, self.handle = self.handle, None
                await self.service.fclose(handle)
            self.blocks.clear()

    async def get(self, pos):
        if not 0 <= pos < self.size:
            raise ValueError('Read outside clip')
        start = pos - pos % self.block
        async with self.lock:
            if start in self.blocks:
                self.hits += 1
                self.blocks.move_to_end(start)
            else:
                async with asyncio.timeout(20):
                    if self.handle is None:
                        self.handle = await self.service.fopen(self.path, 'r')
                        self.position = 0
                    consecutive = self.position == start
                    if not consecutive:
                        self.position = None
                        await self.service.fseek(self.handle, start)
                    # Small initial reads for probes and scrubbing. Grow the
                    # sequential window to amortize per-request Wi-Fi latency.
                    count = 8 if consecutive and start > 0 else 1
                    size = min(self.size - start, count * self.block)
                    self.position = None
                    chunk = bytearray()
                    while len(chunk) < size:
                        data = await self.service.fread(self.handle, size-len(chunk))
                        if not data or len(data) > size-len(chunk):
                            raise IOError('Unexpected EOF during preview')
                        self.reads += 1
                        chunk.extend(data)
                    self.position = start + size
                    for i in range(0, size, self.block):
                        self.blocks[start+i] = bytes(chunk[i:i+self.block])
                        self.blocks.move_to_end(start+i)
                        if len(self.blocks) > self.max_blocks:
                            self.blocks.popitem(last=False)
            return self.blocks[start][pos-start:]


class Stream:
    def __init__(self, service, path, size):
        self.cache = BlockCache(service,path,size)
        self.service, self.path, self.size = service, path, size
        self.route = '/' + secrets.token_urlsafe(32) + '/clip.mov'
        self.last = time.monotonic()
        self.prime_lock = asyncio.Lock()
        self.primed = False
        self.smooth = True
        self.report = None
        self.frontier = 0

    async def prime(self, lo, hi):
        # Avoid an initial burst of fragmented range requests from the player.
        if not self.smooth or hi-lo < 4*1024**2:
            return
        async with self.prime_lock:
            if self.primed and abs(lo-self.frontier) < 40*1024**2:
                return
            if lo-lo%self.cache.block in self.cache.blocks and self.primed:
                return
            start = time.monotonic()
            pos = lo - lo%self.cache.block
            end = min(hi+1,lo+64*1024**2)
            try:
                last = 0
                while pos < end and time.monotonic()-start < 9:
                    if self.report and time.monotonic()-last > 0.25:
                        self.report(max(0,pos-lo),end-lo)
                        last = time.monotonic()
                    await self.cache.get(pos)
                    pos += self.cache.block
            finally:
                if self.report:
                    self.report(0,0)
            self.primed = True
            self.frontier = pos

    async def send(self, reader, writer):
        try:
            data = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 6)
            lines = data.decode('latin1').split('\r\n')
            method, route, _ = lines[0].split(' ')
            if method not in ('HEAD','GET') or route != self.route:
                writer.write(b'HTTP/1.1 404 Not Found\r\nConnection: close\r\n\r\n')
                return
            self.last = time.monotonic()
            hdr = {k.lower():v.strip() for k,_,v in (l.partition(':') for l in lines[1:])}
            rng = hdr.get('range')
            try:
                lo,hi = bounds(rng,self.size)
            except ValueError:
                writer.write(f'HTTP/1.1 416 Range Not Satisfiable\r\nContent-Range: bytes */{self.size}\r\nConnection: close\r\n\r\n'.encode())
                return
            status = '206 Partial Content' if rng else '200 OK'
            cr = f'Content-Range: bytes {lo}-{hi}/{self.size}\r\n' if rng else ''
            mime = 'video/mp4' if self.path.lower().endswith(('.mp4','.m4v')) else 'video/quicktime'
            writer.write((f'HTTP/1.1 {status}\r\nContent-Type: {mime}\r\n{cr}'
                          f'Content-Length: {hi-lo+1}\r\nAccept-Ranges: bytes\r\n'
                          'Connection: close\r\nCache-Control: no-store\r\n\r\n').encode())
            await writer.drain()
            if method == 'HEAD':
                return
            await self.prime(lo,hi)
            while lo <= hi and not writer.is_closing() and not reader.at_eof():
                block = await self.cache.get(lo)
                block = block[:hi-lo+1]
                if not block:
                    break
                writer.write(block)
                await asyncio.wait_for(writer.drain(),20)
                lo += len(block)
                if abs(self.frontier-lo)<4*1024**2:
                    self.frontier = max(self.frontier,lo)
                self.last = time.monotonic()
        except (TimeoutError,OSError,ValueError,asyncio.IncompleteReadError,asyncio.LimitOverrunError):
            pass
        finally:
            writer.close()


async def serve(key, session, smooth=True):
    clip = next(c for c in json.loads((STATE/'clips.json').read_text()) if c['id']==key)
    bundle,path = clip['bundle'],clip['path']
    if bundle not in APPS or not path.startswith('/Documents/') or not all(map(valid,path.split('/')[2:])):
        raise ValueError
    serial = json.loads((BASE/'device.json').read_text())['serial']
    async with await create_using_usbmux(serial=serial,connection_type='Network',autopair=False) as phone:
        require_network(phone.service)
        async with await HouseArrestService.create(phone,bundle,documents_only=True) as service:
            require_network(service.service)
            info = await service.stat(path)
            if key_for(serial,bundle,path,info)!=key:
                raise ValueError('Clip changed')
            stream = Stream(service,path,info['st_size'])
            stream.smooth = smooth
            def report(done, total):
                if total:
                    write_json(session+'.buffer',dict(done=done,total=total))
                else:
                    (STATE/(session+'.buffer')).unlink(missing_ok=True)
            stream.report = report
            async with await asyncio.start_server(stream.send,'127.0.0.1',0) as server:
                port = server.sockets[0].getsockname()[1]
                write_json(session,{'url':f'http://127.0.0.1:{port}'+stream.route})
                try:
                    while os.getppid()!=1 and time.monotonic()-stream.last < 300:
                        await asyncio.sleep(1)
                finally:
                    await stream.cache.close()


if __name__=='__main__':
    os.umask(0o077)
    key,session = sys.argv[1:3]
    if not re.fullmatch(r'preview-[A-Fa-f0-9-]{36}\.json',session):
        sys.exit(1)
    try:
        asyncio.run(serve(key,session,'--quick' not in sys.argv[3:]))
    except Exception:
        write_json(session,{'error':'Unable to reach this clip. Refresh the iPhone list and try again.'})
        sys.exit(1)
