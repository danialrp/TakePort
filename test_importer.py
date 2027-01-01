from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, mock
import hashlib
import random

import importer as imp


class Phone:
    def __init__(self, data):
        self.data = data
        self.pos = 0
        self.break_at = None
        self.info = dict(st_size=len(data), st_mtime=datetime(2025, 1, 1),
                         st_birthtime=datetime(2025, 1, 1), st_ifmt='S_IFREG')

    async def stat(self, path):
        return self.info

    async def fopen(self, path, mode):
        assert mode == 'r'
        self.pos = 0
        return 1

    async def fclose(self, h):
        pass

    async def fseek(self, h, start):
        self.pos = start

    async def fread(self, h, n):
        if self.break_at is not None and self.pos >= self.break_at:
            raise ConnectionError
        chunk = self.data[self.pos:self.pos+n]
        self.pos += len(chunk)
        return chunk

    async def get_file_hash(self, path):
        return hashlib.sha1(self.data).digest()


class ImportTest(IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.enterContext(mock.patch.object(imp, 'STATE', self.folder))
        self.part = self.folder/'download.part'
        self.data = random.Random(2).randbytes(163841)
        self.phone = Phone(self.data)
        self.enterContext(mock.patch.object(imp, 'CHUNK', 8192))
        self.enterContext(mock.patch.object(imp, 'verify', return_value=1.5))

    async def fetch(self):
        return await imp.download(self.phone, 'test.mov', self.phone.info.copy(), self.part)

    async def test_resume_and_publish(self):
        self.phone.break_at = 8192
        with self.assertRaises(ConnectionError):
            await self.fetch()
        self.assertEqual(self.part.stat().st_size,8192)
        self.assertFalse((self.folder/'test.mov').exists())
        self.phone.break_at = None
        digest,_ = await self.fetch()
        self.assertEqual(self.part.read_bytes(),self.data)
        existing = self.folder/'test.mov'
        existing.write_bytes(b'previous file')
        result = imp.publish(self.part,self.folder,existing.name,digest)
        self.assertEqual(result.name,'test (1).mov')
        self.assertEqual(existing.read_bytes(),b'previous file')
        self.assertEqual(imp.publish(self.part,self.folder,existing.name,digest),result)

    async def test_arbitrary_resume(self):
        rng = random.Random(747)
        for n in [0,1,65535,65536,len(self.data)] + [rng.randrange(len(self.data)) for _ in range(20)]:
            with self.subTest(n=n):
                self.part.write_bytes(self.data[:n])
                await self.fetch()
                self.assertEqual(self.part.read_bytes(),self.data)

    async def test_corrupt_partial(self):
        self.part.write_bytes(b'X'+self.data[1:-4])
        with self.assertRaises(IOError):
            await self.fetch()
        self.assertFalse(self.part.exists())

    async def test_source_grew(self):
        self.phone.stat = mock.AsyncMock(return_value=dict(self.phone.info, st_size=200000))
        with self.assertRaises(IOError):
            await self.fetch()
        self.assertFalse(self.part.exists())

    async def test_skip_hidden_empty_nonvideo(self):
        self.phone.listdir = mock.AsyncMock(return_value=['.Trash','../outside','zero.mov','clip.MOV','side.txt'])
        self.phone.stat = mock.AsyncMock(side_effect=lambda path:dict(self.phone.info,st_size=0 if 'zero' in path else 123))
        self.assertEqual([p async for p,_ in imp.scan(self.phone)],['/Documents/clip.MOV'])

    async def test_free_space(self):
        with mock.patch.object(imp,'RESERVE',10**20), self.assertRaises(IOError):
            await self.fetch()
        self.assertFalse(self.part.exists())

    async def test_import_once_even_after_move(self):
        self.enterContext(mock.patch.object(imp, 'ROOT', self.folder))
        self.enterContext(mock.patch.object(imp, 'STATE', self.folder))
        self.enterContext(mock.patch.object(imp.asyncio, 'sleep', new=mock.AsyncMock()))
        (self.folder/'.incoming').mkdir()
        db = imp.database()
        self.addCleanup(db.close)
        (self.folder/'auto-since').write_text('1')
        app_id = next(iter(imp.APPS))
        self.phone.listdir = mock.AsyncMock(return_value=['clip.mov'])
        self.phone.service = mock.Mock()
        self.phone.service.mux_device.connection_type = 'Network'
        context = mock.MagicMock()
        context.__aenter__.return_value = self.phone
        self.enterContext(mock.patch.object(imp.HouseArrestService,'create',
                                           new=mock.AsyncMock(return_value=context)))
        async def run():
            return await imp.sync_app(None,'test',app_id,db)
        self.assertEqual(await run(),0)
        clip = self.folder/imp.APPS[app_id]/'clip.mov'
        self.assertEqual(clip.read_bytes(), self.data)
        clip.rename(self.folder/'edited.mov')
        self.assertEqual(await run(),0)
        self.assertFalse(clip.exists())
        self.assertEqual(db.execute('select count(*) from imports').fetchone()[0],1)
        self.phone.data = b'new clip'
        self.phone.info['st_size'] = len(self.phone.data)
        self.assertEqual(await run(),0)
        self.assertEqual(clip.read_bytes(),b'new clip')
        self.assertEqual(db.execute('select count(*) from imports').fetchone()[0],2)
        self.assertFalse(list((self.folder/'.incoming').iterdir()))

    async def test_unavailable_device(self):
        self.enterContext(mock.patch.object(imp,'list_devices',new=mock.AsyncMock(return_value=[])))
        self.enterContext(mock.patch.object(imp,'BASE',self.folder))
        (self.folder/'device.json').write_text('{"serial":"paired-only"}')
        self.assertEqual(await imp.sync(None),('offline',0))

    async def test_usb_only_no_session(self):
        self.enterContext(mock.patch.object(imp, 'BASE', self.folder))
        (self.folder/'device.json').write_text('{"serial":"paired-only"}')
        devices = [mock.Mock(connection_type='USB',serial='paired-only'),
                   mock.Mock(connection_type='Network',serial='other')]
        self.enterContext(mock.patch.object(imp,'list_devices',new=mock.AsyncMock(return_value=devices)))
        with mock.patch.object(imp,'create_using_usbmux') as connect:
            self.assertEqual(await imp.sync(None),('offline',0))
            connect.assert_not_called()

    async def test_both_available_requires_network(self):
        self.enterContext(mock.patch.object(imp, 'BASE', self.folder))
        (self.folder/'device.json').write_text('{"serial":"paired-only"}')
        devices = [mock.Mock(connection_type=t, serial='paired-only') for t in ('USB','Network')]
        self.enterContext(mock.patch.object(imp,'list_devices',new=mock.AsyncMock(return_value=devices)))
        context = mock.MagicMock()
        context.__aenter__.return_value.service.mux_device.connection_type = 'USB'
        with mock.patch.object(imp,'create_using_usbmux',new=mock.AsyncMock(return_value=context)) as connect:
            with self.assertRaises(ConnectionError):
                await imp.sync(None)
            connect.assert_awaited_once_with(serial='paired-only',connection_type='Network',autopair=False)

    async def test_pause(self):
        (self.folder/'paused').touch()
        with self.assertRaises(imp.Paused):
            await self.fetch()
        self.assertFalse(self.part.exists())

    async def test_reject_usb_app_service(self):
        context = mock.MagicMock()
        context.__aenter__.return_value.service.mux_device.connection_type = 'USB'
        self.enterContext(mock.patch.object(imp, 'ROOT', self.folder))
        self.enterContext(mock.patch.object(imp.HouseArrestService,'create',new=mock.AsyncMock(return_value=context)))
        with self.assertRaises(ConnectionError):
            await imp.sync_app(None,'test',next(iter(imp.APPS)),None)

    async def test_moviepro_finalization(self):
        for suffix, expected in ((b'\0\0\0\x08wide',True),(b'finished',False)):
            phone = Phone(b'content'+suffix)
            self.assertEqual(await imp.moviepro_writing(phone,'/Documents/recording-in-progress.mov',len(phone.data)),expected)

    async def test_manual_by_default(self):
        self.assertIsNone(imp.auto_since())
        self.assertFalse(imp.requested('a',self.phone.info,False))
        (self.folder/'request-a').touch()
        self.assertTrue(imp.requested('a', self.phone.info, True))
        self.assertFalse(imp.requested('b', self.phone.info, False))
        (self.folder/'auto-since').write_text('9999999999')
        self.assertFalse(imp.requested('b',self.phone.info,False))
        (self.folder/'auto-since').write_text('1')
        self.assertTrue(imp.requested('b',self.phone.info,False))
        self.assertFalse(imp.requested('b',self.phone.info,True))
        (self.folder/'auto-since').unlink()
        self.assertFalse(imp.requested('b',self.phone.info,False))

    async def test_cancel_before_writing(self):
        with self.assertRaises(imp.Paused):
            await imp.download(self.phone,'clip.mov',self.phone.info,self.part,lambda:False)
        self.assertEqual(self.part.stat().st_size,0)

    async def test_catalog_then_import_exact_selection(self):
        self.enterContext(mock.patch.object(imp,'ROOT',self.folder))
        self.enterContext(mock.patch.object(imp.asyncio,'sleep',new=mock.AsyncMock()))
        (self.folder/'.incoming').mkdir()
        db=imp.database()
        self.addCleanup(db.close)
        app_id=list(imp.APPS)[1]
        self.phone.listdir=mock.AsyncMock(return_value=['bad.mov','keep.mov'])
        self.phone.service=mock.Mock()
        self.phone.service.mux_device.connection_type='Network'
        context=mock.MagicMock()
        context.__aenter__.return_value=self.phone
        self.enterContext(mock.patch.object(imp.HouseArrestService,'create',new=mock.AsyncMock(return_value=context)))
        catalog=[]
        self.assertEqual(await imp.sync_app(None,'paired',app_id,db,catalog),0)
        self.assertEqual(len(catalog),2)
        self.assertEqual(self.phone.pos,0)
        self.assertFalse(list(self.folder.rglob('*.mov')))
        flag=self.folder/('request-'+catalog[1]['id'])
        flag.touch()
        self.assertEqual(await imp.sync_app(None,'paired',app_id,db,[]),0)
        self.assertFalse(flag.exists())
        self.assertEqual([p.name for p in self.folder.rglob('*.mov')],['keep.mov'])
        self.assertEqual((self.folder/imp.APPS[app_id]/'keep.mov').read_bytes(),self.data)
        self.assertEqual(db.execute('select count(*) from imports').fetchone()[0],1)

    async def test_preview_ranges(self):
        from preview import Stream
        from asyncio import start_server,open_connection
        stream=Stream(self.phone,'test.mov',len(self.data))
        async with await start_server(stream.send,'127.0.0.1',0) as server:
            for spec,status,expected in [('bytes=11-18',206,self.data[11:19]),
                                         ('bytes=-20',206,self.data[-20:]),
                                         ('bytes=512-',206,self.data[512:]),
                                         ('bytes=999999-',416,b'')]:
                r,w=await open_connection('127.0.0.1',server.sockets[0].getsockname()[1])
                w.write(f'GET {stream.route} HTTP/1.1\r\nRange: {spec}\r\n\r\n'.encode())
                await w.drain()
                header,body=(await r.read()).split(b'\r\n\r\n')
                self.assertIn(str(status).encode(),header.splitlines()[0])
                self.assertEqual(body,expected)
                w.close()
                await w.wait_closed()
