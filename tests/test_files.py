"""The real Mac exchange and native iOS publisher, with a temporary AFC filesystem."""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import plistlib
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, AsyncMock
from uuid import uuid4

from hypothesis import given, settings, strategies as st

import shared_files as f
from tools import renew_receiver as renewal


class Phone:
    def __init__(self, base):
        self.base = base
        self.service = SimpleNamespace(mux_device=SimpleNamespace(connection_type='Network'))

    def path(self, key):
        assert key == f.ROOT or key.startswith(f.ROOT+'/')
        return self.base/key.removeprefix('/Documents/')

    async def stat(self, key):
        p = self.path(key)
        st = p.lstat()
        return dict(st_ifmt='S_IFLNK' if p.is_symlink() else 'S_IFDIR' if p.is_dir() else 'S_IFREG',
                    st_size=st.st_size, st_mtime=datetime.fromtimestamp(st.st_mtime, timezone.utc),
                    st_birthtime=datetime.fromtimestamp(st.st_birthtime, timezone.utc))

    async def exists(self, key): return self.path(key).exists()
    async def listdir(self, key): return [p.name for p in self.path(key).iterdir()]
    async def get_file_contents(self, key): return self.path(key).read_bytes()
    async def set_file_contents(self, key, data): self.path(key).write_bytes(data)
    async def get_file_hash(self, key): return hashlib.sha1(self.path(key).read_bytes()).digest()
    async def get_file_hash_range(self, key, start, length):
        return hashlib.sha1(self.path(key).read_bytes()[start:start+length]).digest()
    async def rename(self, src, dest): self.path(src).rename(self.path(dest))
    async def fopen(self, key, mode): return self.path(key).open(mode+'b')
    async def fwrite(self, handle, data): handle.write(data)
    async def fread(self, handle, length): return handle.read(length)
    async def fseek(self, handle, offset): handle.seek(offset)
    async def fclose(self, handle): handle.close()


class Exchange(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.binary = Path(temp.name)/'publisher'
        subprocess.run(['swiftc','-warnings-as-errors','-parse-as-library','ios/SharedFiles.swift',
                        'tests/SharedHarness.swift','-o',cls.binary],check=True)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base/'phone/Shared'
        self.native()
        self.phone = Phone(self.root.parent)
        self.mac = self.base/'mac'
        self.mac.mkdir()
        (self.base/'destination.txt').write_text(str(self.mac))
        self.events = []
        self.x = f.Exchange(self.phone,self.base,lambda phase,**data:self.events.append((phase,data)))
        self.x.wake = AsyncMock(side_effect=self.native)
        self.file = self.base/'clip.bin'
        self.file.write_bytes(b'abcdefghij')
        self.job = self.upload()
        self.stage = self.root/('.tp-'+self.job['id']+'.partial')

    def native(self,*args):
        return json.loads(subprocess.check_output([self.binary,self.root,*args]))

    def upload(self):
        info = self.file.stat()
        return dict(id=str(uuid4()).upper(),action='send',path=str(self.file),name=self.file.name,
                    size=info.st_size,inode=info.st_ino,modified=info.st_mtime)

    def perform(self,job):
        asyncio.run(self.x.perform(job))
        return self.events[-1][1]

    def test_roundtrip_resume_collision_and_lost_receipt_response(self):
        (self.root/self.file.name).write_bytes(b'keep')
        self.stage.write_bytes(b'abc')
        result = self.perform(self.job)
        self.assertEqual(result['location'],'clip (1).bin')
        self.assertEqual(self.events[0][1]['done'],3)
        self.assertFalse(self.stage.exists())
        self.assertEqual(self.perform(self.job),result)
        self.x.wake.assert_awaited_once()
        self.assertEqual(self.perform(self.upload()),result)
        self.assertEqual((self.root/self.file.name).read_bytes(),b'keep')
        items = self.perform(dict(action='list'))['items']
        self.assertEqual(len(items),2)
        item = next(i for i in items if i['name']==result['location'])
        download = dict(action='get',id=str(uuid4()).upper(),**item)
        dest = f.destination(self.base)
        (dest/item['name']).write_bytes(b'preserve')
        partial = dest/('.tp-'+download['id']+'.partial')
        partial.write_bytes(b'abcde')
        out = Path(self.perform(download)['location'])
        self.assertEqual(out.read_bytes(),self.file.read_bytes())
        self.assertEqual((dest/item['name']).read_bytes(),b'preserve')
        self.assertEqual(self.perform(download)['location'],str(out))
        self.assertFalse(partial.exists())

    def test_native_share_copies_and_isolates(self):
        self.assertEqual(self.native(self.file),[self.file.name])
        self.assertEqual(len(self.native(self.file)),2)
        (self.root/'bad').symlink_to(self.file)
        (self.root/'sub').mkdir()
        (self.root/'.hidden').touch()
        self.assertEqual(len(self.native()),2)
        self.assertEqual(len(self.perform(dict(action='list'))['items']),2)

    def test_invalid_manifest_is_not_published(self):
        self.stage.write_bytes(b'bad')
        marker = self.stage.with_suffix('.publish')
        for name in ['../bad','safe.bin']:
            marker.write_text(json.dumps(dict(id=self.job['id'],size=3,name=name,
                 sha256=hashlib.sha256(b'bad' if name.startswith('.') else b'abc').hexdigest())))
            self.assertEqual(self.native(),[])
            self.assertFalse((self.root.parent/'bad').exists())
            self.assertTrue(self.stage.exists())

    def test_zero_bytes_and_unicode(self):
        self.file = self.base/'انتقال 🎥.zip'
        self.file.touch()
        self.assertEqual(self.perform(self.upload())['location'],self.file.name)
        item, = self.perform(dict(action='list'))['items']
        out = self.perform(dict(action='get',id=str(uuid4()).upper(),**item))
        self.assertEqual(Path(out['location']).read_bytes(),b'')

    def test_refuse_mutation_partial_marker_and_usb(self):
        self.stage.write_bytes(b'xxx')
        with self.assertRaises(f.Problem): self.perform(self.job)
        self.stage.unlink()
        self.file.write_bytes(b'changed')
        with self.assertRaises(f.Problem): self.perform(self.job)
        self.phone.service.mux_device.connection_type='USB'
        with self.assertRaises(ConnectionError): self.perform(dict(action='list'))
        self.phone.service.mux_device.connection_type='Network'
        self.phone.path(f.MARK).write_bytes(b'other')
        with self.assertRaises(f.Problem): self.perform(dict(action='list'))

    def test_pause_resume_and_stale_list(self):
        write = self.phone.fwrite
        control = self.base/('file-pause-'+self.job['id'])
        async def pause(handle,data):
            await write(handle,data)
            control.touch()
        with patch.object(f,'BLOCK',3),patch.object(self.phone,'fwrite',pause):
            with self.assertRaises(f.Problem): self.perform(self.job)
        self.assertEqual(self.stage.read_bytes(),b'abc')
        control.unlink()
        self.perform(self.job)
        item, = self.perform(dict(action='list'))['items']
        (self.root/item['name']).write_bytes(b'changed')
        with self.assertRaises(f.Problem):
            self.perform(dict(action='get',id=str(uuid4()).upper(),**item))

    def test_wrong_device_or_mixed_transports(self):
        (self.base/'device.json').write_text(json.dumps(dict(serial='fixture')))
        devices = [SimpleNamespace(serial='fixture',connection_type=t) for t in ['USB','Network']]
        with patch.object(f.imp,'BASE',self.base),patch.object(f.imp,'list_devices',AsyncMock(return_value=devices)):
            for identity in ['other',hashlib.sha256(b'fixture').hexdigest()]:
                with self.assertRaises(f.Problem):
                    asyncio.run(f.run(dict(action='list',destination=identity)))

    def test_failed_or_missing_receipt(self):
        self.x.wake = AsyncMock(side_effect=OSError())
        with patch.object(f.asyncio,'sleep',AsyncMock()),self.assertRaises(f.Problem):
            self.perform(self.job)
        self.assertTrue(self.stage.exists())
        self.stage.with_suffix('.receipt').write_text('{"name":"../foo"}')
        with self.assertRaises(f.Problem): self.perform(self.job)
        self.assertNotIn('complete',[e[0] for e in self.events])

    def test_download_rejects_bad_prefix_and_low_space(self):
        self.native(self.file)
        item, = self.perform(dict(action='list'))['items']
        job = dict(action='get',id=str(uuid4()).upper(),**item)
        part = f.destination(self.base)/('.tp-'+job['id']+'.partial')
        part.write_bytes(b'bad')
        with patch.object(f.shutil,'disk_usage',return_value=SimpleNamespace(free=0)):
            with self.assertRaises(f.Problem): self.perform(job)
        with self.assertRaises(f.Problem): self.perform(job)
        self.assertEqual(part.stat().st_size,0)
        self.assertEqual(Path(self.perform(job)['location']).read_bytes(),self.file.read_bytes())

    @given(st.binary(max_size=250),st.integers(0,250))
    @settings(max_examples=30,deadline=None)
    def test_arbitrary_bytes_and_breaks(self,data,offset):
        self.file.write_bytes(data)
        job = self.upload()
        (self.root/('.tp-'+job['id']+'.partial')).write_bytes(data[:offset])
        saved = self.perform(job)['location']
        self.assertEqual((self.root/saved).read_bytes(),data)
        (self.root/saved).unlink()


class Boundaries(unittest.TestCase):
    @given(st.text(max_size=120),st.integers(1,9999))
    def test_components(self,name,n):
        if f.name_ok(name):
            self.assertEqual(Path(name).parts,(name,))
            alt=f.alternate(name,n)
            self.assertTrue(f.name_ok(alt))
            self.assertNotEqual(name,alt)

    def test_dual_signing_checks_both_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=Path(tmp)
            plugin=app/'PlugIns/TakePortShare.appex'
            plugin.mkdir(parents=True)
            for path,suffix in [(app,''),(plugin,'.share')]:
                (path/'Info.plist').write_bytes(plistlib.dumps(dict(CFBundleIdentifier=renewal.RECEIVER+suffix,
                    CFBundleVersion='7',CFBundleShortVersionString='2.0')))
            def profile(path):
                sub=path.parent==plugin
                return dict(LocalProvision=True,IsXcodeManaged=True,TeamIdentifier=['team'],
                            ProvisionedDevices=['phone'],ExpirationDate=datetime(2030 if sub else 2031,1,1),
                            Entitlements={'application-identifier':'team.'+renewal.RECEIVER+('.share' if sub else '')})
            with patch.object(renewal.subprocess,'run'),patch.object(renewal,'profile',side_effect=profile):
                self.assertEqual(renewal.signed(app,'team','phone')[1],renewal.expiry(profile(plugin/'profile')))
                (plugin/'Info.plist').write_bytes((app/'Info.plist').read_bytes())
                with self.assertRaises(renewal.Stop): renewal.signed(app,'team','phone')
