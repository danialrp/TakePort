from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch, AsyncMock, MagicMock
from hypothesis import given, strategies as st, settings
import asyncio
from pathlib import Path
import tempfile
import json
import preview as pr
from test_importer import Phone

class Blocks(TestCase):
    @given(st.lists(st.integers(0,2047),min_size=1,max_size=40))
    @settings(max_examples=100,deadline=None)
    def test_random_seek_and_eviction(self,offsets):
        async def test():
            data=bytes(range(256))*8
            phone=Phone(data)
            cache=pr.BlockCache(phone,'sample.mov',len(data))
            cache.block=64
            cache.max_blocks=10
            for off in offsets:
                part=await cache.get(off)
                self.assertEqual(part,data[off:(off//64+1)*64])
                self.assertLessEqual(len(cache.blocks),10)
            await cache.close()
            self.assertIsNone(cache.handle)
        asyncio.run(test())

class HTTPPreview(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.data=bytes(range(256))*4096
        self.phone=Phone(self.data)
        self.stream=pr.Stream(self.phone,'phone.mp4',len(self.data))
        self.server=await asyncio.start_server(self.stream.send,'127.0.0.1',0)
        self.port=self.server.sockets[0].getsockname()[1]
    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()
        await self.stream.cache.close()

    async def call(self,method='GET',rng='',route=None):
        reader,writer=await asyncio.open_connection('127.0.0.1',self.port)
        header=f'Range: {rng}\r\n' if rng else ''
        writer.write(f'{method} {route or self.stream.route} HTTP/1.1\r\n{header}\r\n'.encode())
        await writer.drain()
        response=await asyncio.wait_for(reader.read(),4)
        writer.close()
        await writer.wait_closed()
        return response.split(b'\r\n\r\n',1)

    async def test_head_and_whole_body(self):
        h,b=await self.call('HEAD')
        self.assertIn(b'video/mp4',h)
        self.assertIn(b'Content-Length: 1048576',h)
        self.assertEqual(b,b'')
        self.assertEqual(self.phone.pos,0)
        self.assertEqual((await self.call())[1],self.data)

    async def test_missing_route_or_invalid_ranges(self):
        for kwargs in [dict(method='POST'),dict(route='/unavailable')]:
            self.assertIn(b'404',(await self.call(**kwargs))[0])
        for r in ['bytes=1-3,4-7','bytes=-','bytes=-0','bytes=4-0','bytes=a-b','bytes=1048576-']:
            self.assertIn(b'416',(await self.call(rng=r))[0])
        self.assertEqual(self.phone.pos,0)

    async def test_scrub_concurrently_and_reuse(self):
        ranges=[(240001,660300),(0,1),(990001,1048575),(100,999998)]
        results=await asyncio.gather(*(self.call(rng=f'bytes={a}-{b}') for a,b in ranges))
        for (h,body),(a,b) in zip(results,ranges):
            self.assertIn(b'206',h)
            self.assertEqual(body,self.data[a:b+1])
        before=self.stream.cache.reads
        await self.call(rng='bytes=2048-9000')
        self.assertEqual(before,self.stream.cache.reads)
        self.assertGreater(self.stream.cache.hits,0)

    async def test_missing_source_and_recovery(self):
        self.phone.break_at=0
        with self.assertRaises(ConnectionError): await self.stream.cache.get(1234)
        self.phone.break_at=None
        self.assertEqual((await self.stream.cache.get(504))[0:32],self.data[504:536])

    async def test_truncated_stream(self):
        self.phone.data=b'abc'
        with self.assertRaises(IOError):await self.stream.cache.get(0)
        self.assertFalse(self.stream.cache.blocks)

    async def test_large_preview_prime(self):
        data=self.data*6
        stream=pr.Stream(Phone(data),'sample.mov',len(data))
        await stream.prime(0,len(data)-1)
        count=stream.cache.reads
        self.assertGreater(count,0)
        await stream.prime(65536,len(data)-1)
        self.assertEqual(count,stream.cache.reads)
        await stream.cache.close()

    async def test_invalid_app_source(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(pr,'STATE',Path(folder)):
            for bad in ['../missing','/Documents/../anything','/Documents/.Trash/file.mov']:
                (Path(folder)/'clips.json').write_text(json.dumps([{'id':'x','bundle':next(iter(pr.APPS)),'path':bad}]))
                with self.assertRaises(ValueError):await pr.serve('x','test')

    async def test_quick_skips_warmup(self):
        stream=pr.Stream(self.phone,'test.mov',len(self.data))
        stream.smooth=False
        await stream.prime(0,64000000)
        self.assertEqual(stream.cache.reads,0)
        self.assertFalse(stream.cache.blocks)

    async def test_progress_and_invalid_offsets(self):
        data=self.data*6
        stream=pr.Stream(Phone(data),'sample.mov',len(data))
        reports=[]
        stream.report=lambda n,size:reports.append((n,size))
        await stream.prime(0,len(data)-1)
        self.assertEqual(reports[0],(0,len(data)))
        self.assertEqual(reports[-1],(0,0))
        for offset in [-1,len(data),len(data)+1]:
            with self.assertRaises(ValueError):await stream.cache.get(offset)
        await stream.cache.close()
