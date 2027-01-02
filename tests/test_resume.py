"""End-to-end Device Hub fixtures use a real Swift inbox and no physical devices."""
import asyncio
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch, AsyncMock
from uuid import uuid4

from hypothesis import given, strategies as st
import coredevice_send as core
import health
import send_photos as send
from tests.test_send_photos import job_for


def entry(size):
    return dict(metadata=dict(size=size), resources=dict(isDirectory=False,isSymbolicLink=False))


class Boundaries(unittest.TestCase):
    @given(st.integers(1, 40000), st.integers(64, 2048), st.integers(0, 128))
    def test_checkpoint_selection(self, size, block, skipped):
        uid = str(uuid4()).upper()
        digest = 'a'*64
        listing = {}
        expected = {}
        for i, start in enumerate(range(0, size, block)):
            length = min(block, size-start)
            name = f'{uid}.{digest}.{i:08d}.0123456789ab.tpchunk'
            listing[name] = entry(length if i != skipped else length-1)
            if i != skipped:
                expected[i] = length
        result = core.segment_map(listing, uid, digest, size, block)
        self.assertEqual(result, expected)
        self.assertLessEqual(sum(result.values()), size)

    def test_no_partial_symlink_or_wrong_digest(self):
        uid = str(uuid4()).upper()
        name = uid + '.' + 'a'*64 + '.00000000.0123456789ab.tpchunk'
        item = entry(10)
        with self.assertRaises(core.Unavailable):
            core.segment_map({name:item},uid,'b'*64,10,10)
        item['resources']['isSymbolicLink'] = True
        with self.assertRaises(core.Unavailable):
            core.segment_map({name:item},uid,'a'*64,10,10)

    def test_recovery_refuses_publications(self):
        uid = str(uuid4()).upper()
        for ext in ('.ready','.working','.commit','.json','.discard'):
            result = health.pending({uid+'.payload':entry(2),uid+ext:entry(4),'../file.part':entry(1)})
            self.assertEqual(len(result),1)
            self.assertFalse(result[0]['canDiscard'])

    def test_fence_stops_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / 'clip.mov'
            media.write_bytes(b'test')
            job = dict(job_for(media),durable=True)
            output = io.StringIO()
            async def transfer(_,emit,extend):
                emit('saving',4)
                self.assertTrue((root/'state/outgoing'/(job['id']+'.published')).is_file())
                raise TimeoutError()
            with patch.object(send.imp,'BASE',root), patch.object(send.imp,'STATE',root/'state'), \
                 patch.object(send,'run',AsyncMock(side_effect=transfer)) as run, redirect_stdout(output):
                for _ in range(2):
                    with patch('sys.stdin',io.StringIO(json.dumps(job))):
                        send.main()
                run.assert_awaited_once()
            self.assertEqual([json.loads(line)['phase'] for line in output.getvalue().splitlines()],
                             ['saving','unknown','unknown'])


class Resume(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.harness = Path(folder.name)/'inbox'
        subprocess.run(['swiftc','-warnings-as-errors','ios/Inbox.swift','tests/InboxHarness.swift','-o',cls.harness],check=True)

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(health,'STATE',self.tmp))
        self.root = self.tmp/'inbox'
        self.root.mkdir()
        self.source = self.tmp/'Resume video.mov'
        self.source.write_bytes(bytes(range(251))*3)
        self.job = dict(job_for(self.source),background=True)
        self.uid = self.job['id']
        self.phone = core.CoreDevice('test',send.RECEIVER,send.ROOT)
        self.phone.receiver_build = 5
        self.phone.supports_background = AsyncMock(return_value=True)
        self.phone.listing = self.listing
        self.phone.write = self.write
        self.phone.wake = self.wake
        self.phone.read_json = AsyncMock(side_effect=lambda name,items: json.loads((self.root/name).read_bytes()))
        self.writes = []
        self.events = []
        self.results = []
        self.enterContext(patch.object(core,'SEGMENT',256))

    async def listing(self):
        return {p.name:entry(p.stat().st_size) for p in self.root.iterdir()}

    async def write(self,source,name,timeout):
        target = self.root / name
        self.assertFalse(target.exists())
        self.writes.append(name)
        shutil.copyfile(source,target)

    async def wake(self):
        out = subprocess.check_output([self.harness,self.root,'video',self.source,'--background'],text=True)
        self.results.append(out.strip())

    async def send(self,check=False):
        def emit(phase,done=0,message=''):
            self.events.append((phase,done))
        await core.send_wifi(self.phone,dict(self.job,check=check),self.source,'mov',emit,wait=0,background=True)

    async def interrupt(self):
        async def stop(source,name,timeout):
            if self.writes:
                (self.root/name).write_bytes(b'incomplete')
                raise TimeoutError()
            await self.write(source,name,timeout)
        self.phone.write = stop
        await self.send()
        self.assertEqual(self.events[-1][0],'blocked')
        self.assertFalse(self.results)
        self.phone.write = self.write
        self.events.clear()

    async def test_interrupt_resume_and_real_receiver(self):
        await self.interrupt()
        await self.send()
        self.assertEqual(self.events[:3],[('sending',256),('sending',512),('sending',753)])
        self.assertEqual(self.events[-1][0],'saved')
        self.assertEqual(len(self.writes),4)
        self.assertTrue(self.results[0].startswith('1 Saved'))
        self.assertEqual(list(await self.listing()),[self.uid+'.json'])
        await self.send(check=True)
        await self.send()
        self.assertEqual([s for s,_ in self.events[-2:]],['saved','unknown'])
        self.assertEqual(len(self.results),1)

    async def test_corrupt_chunk_never_reaches_photos(self):
        await self.interrupt()
        (self.root/self.writes[0]).write_bytes(b'x'*256)
        await self.send()
        self.assertEqual(self.events[-1][0],'failed')
        self.assertTrue(self.results[0].startswith('0 '))

    async def test_cancel_unpublished_only(self):
        await self.interrupt()
        other = self.root / (str(uuid4()).upper()+'.payload')
        other.write_bytes(b'preserve')
        await health.discard(self.phone,self.uid)
        self.assertEqual(list(self.root.iterdir()),[other])
        self.assertTrue(self.results[0].startswith('0 Incomplete'))
        self.assertTrue(self.source.is_file())

    async def test_unexpected_contents_refused(self):
        stage = self.root/(self.uid+'.part')
        stage.mkdir()
        bad = stage / 'media.mov'
        bad.symlink_to(self.source)
        (self.root/(self.uid+'.discard')).write_text(json.dumps(dict(id=self.uid,action='discard-staging')))
        await self.wake()
        self.assertTrue(bad.is_symlink())
        self.assertTrue(self.source.exists())
        self.assertTrue(self.results[0].startswith('0 empty'))

    async def test_recovery_never_touches_published_jobs(self):
        await self.interrupt()
        (self.root/(self.uid+'.commit')).write_text('pending')
        with self.assertRaises(core.Unavailable):
            await health.discard(self.phone,self.uid)
        self.assertFalse(self.results)
        self.assertEqual(len(self.writes),1)

    async def test_staged_only_no_launch(self):
        await self.interrupt()
        await self.wake()
        self.assertEqual(self.results,['0 empty'])

    async def test_changed_source_invalidates_resume(self):
        await self.interrupt()
        self.source.write_bytes(b'x'*self.job['size'])
        await self.send()
        self.assertEqual(self.events[-1][0],'blocked')
        self.assertFalse(self.results)

    async def test_diagnostics_report_and_offline(self):
        with patch.object(health,'loaded',return_value=True),patch.object(health.renewal,'STATUS',self.tmp/'absent'):
            self.phone.require_wifi = AsyncMock(side_effect=core.Unavailable("offline"))
            report = await health.diagnose(self.phone)
            self.assertFalse(report['rows'][-1]['ok'])
            self.phone.supports_background.assert_not_awaited()
            self.phone.require_wifi = AsyncMock()
            await self.interrupt()
            report = await health.diagnose(self.phone)
            self.assertTrue(report['jobs'][0]['canDiscard'])
            self.assertTrue(report['cleanup'])


class LiveInventoryRetry(unittest.IsolatedAsyncioTestCase):
    async def test_inventory_rechecks_network_without_writes(self):
        device = core.CoreDevice('test',send.RECEIVER,send.ROOT)
        device.require_wifi = AsyncMock()
        info = dict(apps=[dict(bundleIdentifier=send.RECEIVER,bundleVersion='5')])
        device.command = AsyncMock(side_effect=[core.Unavailable(),info])
        self.assertTrue(await device.supports_background())
        self.assertEqual(device.require_wifi.await_count,2)
        self.assertTrue(all(call.args[:3]==('device','info','apps') for call in device.command.await_args_list))

    async def test_usb_between_inventory_attempts(self):
        device = core.CoreDevice('test',send.RECEIVER,send.ROOT)
        device.require_wifi = AsyncMock(side_effect=[None,core.Unavailable()])
        device.command = AsyncMock(side_effect=TimeoutError())
        with self.assertRaises(core.Unavailable):
            await device.supports_background()
        device.command.assert_awaited_once()

    async def test_failed_discovery_never_pins_a_transport(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'device.json').write_text('{"serial":"test"}')
            file = root/'sample.jpg'
            file.write_bytes(b'test')
            job = dict(job_for(file),durable=True,background=True)
            with patch.object(send.imp,'BASE',root), patch.object(send.imp,'list_devices',AsyncMock(return_value=[])), \
                    patch.object(core.CoreDevice,'require_wifi',AsyncMock(side_effect=core.Unavailable())):
                await send.run(job,lambda *args,**kw: None)
                self.assertFalse((root/'state/outgoing'/(job['id']+'.route')).exists())

    async def test_durable_device_check_skips_discovery_of_apps(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'device.json').write_text('{"serial":"test"}')
            file = root/'sample.jpg'
            file.write_bytes(b'test')
            job = dict(job_for(file),durable=True,background=True)
            with patch.object(send.imp,'BASE',root), patch.object(send.imp,'list_devices',AsyncMock(return_value=[])), \
                    patch.object(core.CoreDevice,'supports_background',AsyncMock()) as inventory, \
                    patch.object(core.CoreDevice,'listing',AsyncMock(return_value={job['id']+'.json':{}})), \
                    patch.object(core.CoreDevice,'read_json',AsyncMock(return_value=dict(id=job['id'],status='saved'))), \
                    patch.object(core.CoreDevice,'write',AsyncMock()) as write, \
                    patch.object(core.CoreDevice,'wake',AsyncMock()) as wake:
                send.remember_route(job,'device')
                file.unlink()
                events = []
                await send.run(dict(job,check=True),lambda phase,*a,**kw:events.append(phase))
                self.assertEqual(events,['saved'])
                inventory.assert_not_awaited()
                wake.assert_not_awaited()
                write.assert_not_awaited()
