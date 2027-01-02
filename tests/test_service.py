import asyncio, fcntl, json, os, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import importer as imp
import preview
from test_importer import Phone

class Agent(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.state=self.root/'state'
        self.state.mkdir()
        self.dest=self.root/'new'
        self.dest.mkdir()
        (self.state/'destination.txt').write_text(str(self.dest))
        (self.root/'device.json').write_text('{"serial":"test"}')
        self.enterContext(patch.multiple(imp,BASE=self.root,STATE=self.state,ROOT=self.dest))
        self.enterContext(patch.multiple(preview,BASE=self.root,STATE=self.state))
        self.addCleanup(os.umask,os.umask(0o077))
        self.dev=MagicMock(serial='test',connection_type='Network')
        self.enterContext(patch.object(imp,'list_devices',AsyncMock(return_value=[self.dev])))
        self.session=MagicMock()
        self.phone=self.session.__aenter__.return_value
        self.phone.paired=True
        self.phone.service.mux_device.connection_type='Network'
        self.connector=AsyncMock(return_value=self.session)
        for mod in (imp,preview):
            self.enterContext(patch.object(mod,'create_using_usbmux',self.connector))
        self.context=MagicMock()
        self.files=Phone(b'video'*408)
        self.files.service=MagicMock()
        self.files.service.mux_device.connection_type='Network'
        self.files.listdir=AsyncMock(return_value=['clip.mov'])
        self.context.__aenter__.return_value=self.files
        self.enterContext(patch.object(imp.HouseArrestService,'create',AsyncMock(return_value=self.context)))
    def read(self,name):
        return json.loads((self.state/name).read_text())
    def test_locks_and_pause(self):
        with (self.state/'lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            self.assertEqual(imp.main(),0)
        (self.state/'paused').touch()
        self.assertEqual(imp.main(),0)
        self.connector.assert_not_called()
    def test_unpaired(self):
        self.phone.paired=False
        self.assertEqual(imp.main(),1)
        self.assertEqual(self.read('last-check.json')['connection'],'unpaired')
    def test_destination_unmounted(self):
        self.dest.rmdir()
        self.assertEqual(imp.main(),1)
        self.assertFalse(self.dest.exists())
        self.assertFalse((self.state/'running.json').exists())
    def test_broken_app_retains_queue(self):
        flag=self.state/('request-'+'2'*64)
        flag.touch()
        self.files.listdir.side_effect=OSError()
        self.assertEqual(imp.main(),1)
        self.assertTrue(flag.exists())
        self.assertEqual(self.read('last-check.json')['errors'],2)
    def test_stale_selection(self):
        flag=self.state/('request-'+'1'*64)
        flag.touch()
        self.assertEqual(imp.main(),0)
        self.assertFalse(flag.exists())
        self.assertEqual(self.files.pos,0)
    def test_pause_in_scan(self):
        self.files.listdir.side_effect=imp.Paused()
        self.assertEqual(imp.main(),0)
        self.assertEqual(self.read('last-check.json')['connection'],'paused')
    def test_end_to_end_manual_with_real_video(self):
        clip=self.root/'fixture.mov'
        subprocess.run(['ffmpeg','-loglevel','error','-nostdin','-f','lavfi','-i',
            'testsrc2=size=96x64:duration=0.5:rate=12','-c:v','mpeg4',str(clip)],check=True)
        self.files.data=clip.read_bytes()
        self.files.info['st_size']=len(self.files.data)
        self.assertEqual(imp.main(),0)
        catalog=self.read('clips.json')
        self.assertEqual(len(catalog),2)
        self.assertFalse(list(self.dest.rglob('*.mov')))
        self.assertNotEqual(catalog[0]['id'],catalog[1]['id'])
        flag=self.state/('request-'+catalog[1]['id'])
        flag.touch()
        self.assertEqual(imp.main(),0)
        self.assertFalse(flag.exists())
        dest=self.dest/catalog[1]['app']/'clip.mov'
        self.assertEqual(dest.read_bytes(),self.files.data)
        self.assertEqual(self.read('history.json')[0]['path'],str(dest))
        self.assertEqual(imp.main(),0)
        self.assertEqual(list(self.dest.rglob('*.mov')),[dest])
        self.assertFalse(list((self.dest/'.incoming').iterdir()))
    def test_native_batch_to_both_app_folders(self):
        clip = self.root / "sample.mov"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=128x96:duration=1:rate=12", "-c:v",
                        "mpeg4", clip], check=True, timeout=30)
        self.files.data = clip.read_bytes()
        self.files.info["st_size"] = len(self.files.data)
        self.assertEqual(imp.main(), 0)
        ids = [row["id"] for row in self.read("clips.json")]
        self.assertEqual(len(set(ids)), 2)
        harness = self.root / "batch"
        subprocess.run(["swiftc", "-parse-as-library", "-warnings-as-errors",
                        "Review.swift", "ReviewMedia.swift", "tests/ReviewHarness.swift",
                        "-o", harness], check=True, timeout=100)
        subprocess.run([harness, self.state, "--batch", *ids, *ids], check=True, timeout=30)
        self.assertEqual(len(list(self.state.glob("request-*"))), 2)
        self.assertEqual(imp.main(), 0)
        self.assertEqual(imp.main(), 0)
        self.assertFalse(list(self.state.glob("request-*")))
        self.assertFalse((self.state / "auto-since").exists())
        self.assertEqual(len(list(self.dest.rglob("*.mov"))), 2)
        for app in imp.APPS.values():
            self.assertEqual((self.dest / app / "clip.mov").read_bytes(), self.files.data)
        self.assertCountEqual([row["id"] for row in self.read("history.json")], ids)

    def test_preview_without_import(self):
        self.assertEqual(imp.main(),0)
        clip=self.read('clips.json')[0]
        async def request():
            task=asyncio.create_task(preview.serve(clip['id'],'test.json'))
            try:
                for i in range(100):
                    if (self.state/'test.json').exists():break
                    await asyncio.sleep(.01)
                from urllib.parse import urlparse
                u=urlparse(self.read('test.json')['url'])
                self.assertEqual(u.hostname,'127.0.0.1')
                r,w=await asyncio.open_connection(u.hostname,u.port)
                w.write(f'GET {u.path} HTTP/1.1\r\nRange: bytes=0-199\r\n\r\n'.encode())
                await w.drain()
                self.assertEqual((await r.read()).split(b'\r\n\r\n',1)[1],self.files.data[:200])
                w.close()
                await w.wait_closed()
            finally:
                task.cancel()
                await asyncio.gather(task,return_exceptions=True)
        asyncio.run(request())
        self.assertFalse(list(self.dest.rglob('*.mov')))
        self.files.info['st_size']+=1
        with self.assertRaises(ValueError):
            asyncio.run(preview.serve(clip['id'],'broken.json'))

    def test_collision_fails_without_names_left(self):
        name='clip.mov'
        old=self.dest/name
        old.write_bytes(b'do not overwrite')
        pending=self.dest/'new.part'
        pending.write_bytes(b'new')
        with patch.object(imp,'range',return_value=[0],create=True):
            with self.assertRaises(IOError): imp.publish(pending,self.dest,name,imp.checksum(pending))
        self.assertEqual(old.read_bytes(),b'do not overwrite')

    def test_nested_and_stable(self):
        self.files.listdir.side_effect=lambda path:['shoot'] if path=='/Documents' else ['.Trash','preview.mov']
        self.files.stat=AsyncMock(side_effect=lambda p:dict(self.files.info,st_ifmt='S_IFDIR' if p.endswith('shoot') else 'S_IFREG'))
        self.assertEqual(imp.main(),0)
        self.assertEqual([c['path'] for c in self.read('clips.json')],['/Documents/shoot/preview.mov']*2)
        self.assertFalse(list(self.dest.rglob('*.mov')))

    def test_valid_file_becomes_unreadable(self):
        self.assertEqual(imp.main(),0)
        key=self.read('clips.json')[0]['id']
        (self.state/('request-'+key)).touch()
        self.files.break_at=0
        self.assertEqual(imp.main(),1)
        self.assertFalse(list(self.dest.rglob('*.mov')))
        self.assertTrue((self.state/('request-'+key)).exists())

    def test_audio_only_rejected(self):
        clip=self.root/'silent.mov'
        subprocess.run(['ffmpeg','-loglevel','error','-nostdin','-f','lavfi','-i',
            'anullsrc=r=48000:cl=stereo','-t','0.5','-c:a','aac',str(clip)],check=True)
        with self.assertRaises(ValueError):imp.verify(clip)

    def test_corrupt_resume_metadata(self):
        partial=self.dest/'test.part'
        partial.write_bytes(self.files.data+b'extra')
        with self.assertRaisesRegex(IOError,'oversize'):
            asyncio.run(imp.download(self.files,'clip.mov',self.files.info,partial))
        partial.write_bytes(b'X'*200)
        with self.assertRaisesRegex(IOError,'partial mismatch'):
            asyncio.run(imp.download(self.files,'clip.mov',self.files.info,partial))
        self.assertFalse(partial.exists())

    def test_empty_read(self):
        self.files.fread=AsyncMock(return_value=b'')
        with self.assertRaisesRegex(IOError,'unexpected read length'):
            asyncio.run(imp.download(self.files,'clip.mov',self.files.info,self.dest/'empty.part'))

    def test_project_and_renamed_duplicate(self):
        config = self.state/'management.json'
        config.write_text(json.dumps(dict(project='Demo',folders='{project}/{date}/{app}',
                                         filename='Take-{take}',reuse=True)))
        with patch.object(imp,'verify',return_value=2):
            self.assertEqual(imp.main(),0)
            first=self.read('clips.json')[0]
            (self.state/('request-'+first['id'])).touch()
            self.assertEqual(imp.main(),0)
            saved=Path(self.read('history.json')[0]['path'])
            self.assertEqual(saved.name,'Take-001.mov')
            self.assertEqual(saved.parent.name,first['app'])
            self.assertEqual(saved.parent.parent.name,'2025-01-01')
            self.assertEqual(saved.parent.parent.parent,self.dest/'Demo')
            self.files.listdir.return_value=['renamed.mov']
            self.assertEqual(imp.main(),0)
            second=self.read('clips.json')[0]
            (self.state/('request-'+second['id'])).touch()
            self.assertEqual(imp.main(),0)
            latest=self.read('history.json')[0]
            self.assertEqual(latest['duplicate'],'Reused copy')
            self.assertEqual(Path(latest['path']),saved)
            self.assertEqual(len(list(self.dest.rglob('*.mov'))),1)
            saved.write_bytes(b'!'*len(self.files.data))
            self.files.listdir.return_value=['third.mov']
            self.assertEqual(imp.main(),0)
            (self.state/('request-'+self.read('clips.json')[0]['id'])).touch()
            self.assertEqual(imp.main(),0)
            latest=self.read('history.json')[0]
            self.assertIsNone(latest['duplicate'])
            self.assertEqual(Path(latest['path']).name,'Take-002.mov')
            self.assertEqual(saved.read_bytes(),b'!'*len(self.files.data))

    def test_storage_and_invalid_preferences_preserve_queue(self):
        self.phone.get_value=AsyncMock(return_value=123456)
        self.assertEqual(imp.main(),0)
        self.assertEqual(self.read('phone-storage.json')['free'],123456)
        self.phone.get_value.side_effect=TimeoutError()
        self.assertEqual(imp.main(),0)
        flag=self.state/('request-'+self.read('clips.json')[0]['id'])
        flag.touch()
        (self.state/'management.json').write_text('{"folders":"../unsafe"}')
        self.assertEqual(imp.main(),1)
        self.assertTrue(flag.exists())
        self.assertFalse((self.root/'unsafe').exists())
