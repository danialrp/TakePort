"""Isolated locked-delivery protocol. Never discover or launch a physical iPhone."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import coredevice_send as core
import send_photos as send
from tests.test_send_photos import job_for


class LockedDelivery(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.harness = Path(temp.name)/'swift-inbox'
        subprocess.run(['swiftc', '-warnings-as-errors', 'ios/Inbox.swift', 'tests/InboxHarness.swift',
                        '-o', cls.harness], check=True)

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.home/'inbox'
        self.root.mkdir()
        (self.home/'device.json').write_text('{"serial":"test"}')
        self.file = self.home/'file 1.jpg'
        self.file.write_bytes(b'fake photo')
        self.job = dict(job_for(self.file), background=True)
        self.phone = core.CoreDevice('test', send.RECEIVER, send.ROOT)
        self.phone.require_wifi = AsyncMock()
        self.phone.command = AsyncMock(return_value={'apps':[
            dict(bundleIdentifier=send.RECEIVER,bundleVersion='4')]})
        self.phone.listing = self.listing
        self.phone.read_json = self.read
        self.phone.write = AsyncMock(side_effect=self.write)
        self.phone.wake = AsyncMock(side_effect=self.wake)
        self.events = []
        self.enterContext(patch.object(send.imp,'BASE',self.home))
        self.mux = self.enterContext(patch.object(send.imp,'list_devices',AsyncMock(return_value=[])))
        self.connect = self.enterContext(patch.object(send.imp,'create_using_usbmux',AsyncMock()))
        self.enterContext(patch.object(core,'CoreDevice',return_value=self.phone))

    async def listing(self):
        return {f.name: {'metadata':{'size':f.stat().st_size}} for f in self.root.iterdir()}

    async def read(self, name, listing):
        return json.loads((self.root/name).read_bytes())

    async def write(self, src, name, timeout):
        with (self.root/name).open('xb') as f:
            f.write(src.read_bytes())

    def consume(self, mode='photo'):
        return subprocess.check_output([self.harness, self.root, mode, self.file, '--background'],text=True)

    async def wake(self):
        self.assertIn('1 Saved to Photos',self.consume())
        self.assertIn('0 empty',self.consume())

    def event(self, phase, *args, **kwargs):
        self.events.append(phase)

    async def test_mixed_queue_both_discovery_states_and_check(self):
        for i,ext in enumerate(('jpg','mov','png','mp4')):
            self.file = self.home/f'item {i}.{ext}'
            self.file.write_bytes(f'test media {i}'.encode())
            self.mux.return_value = [SimpleNamespace(serial='test',connection_type='Network')] if i%2 else []
            job = dict(job_for(self.file),background=True)
            async def wake():
                mode = 'video' if ext in ('mov','mp4') else 'photo'
                self.assertIn('1 Saved to Photos',self.consume(mode))
                self.assertIn('0 empty',self.consume(mode))
            self.phone.wake.side_effect = wake
            await send.run(job,self.event)
            self.assertEqual(self.events[-3:],['sending','saving','saved'])
            await send.run(dict(job,check=True),self.event)
            self.assertEqual(self.events[-1],'saved')
            receipt = json.loads((self.root/(job['id']+'.json')).read_bytes())
            self.assertEqual(receipt,dict(id=job['id'],status='saved',background=True))
            self.assertFalse((self.root/'receiver.json').exists())
        self.connect.assert_not_awaited()
        self.assertEqual(self.phone.write.await_count,8)
        self.assertEqual(self.phone.wake.await_count,4)
        self.assertEqual(len(list(self.root.iterdir())),4)

    async def test_background_ignores_foreground_and_unpublished_files(self):
        uid = self.job['id']
        data = self.file.read_bytes()
        meta = dict(id=uid, name=self.file.name, size=len(data), ext='jpg',
                    sha256=hashlib.sha256(data).hexdigest())
        (self.root/(uid+'.payload')).write_bytes(data)
        self.assertIn('0 empty',self.consume())
        (self.root/(uid+'.commit')).write_text(json.dumps(meta))
        self.assertIn('0 empty',self.consume())
        (self.root/(uid+'.ready')).mkdir()
        self.assertIn('0 empty',self.consume())
        self.assertFalse((self.root/(uid+'.json')).exists())

    async def test_lost_wake_ack_uses_receipt(self):
        async def committed():
            await self.wake()
            raise TimeoutError()
        self.phone.wake.side_effect = committed
        await send.run(self.job,self.event)
        self.assertEqual(self.events[-1],'saved')
        self.phone.wake.assert_awaited_once()

    async def test_wake_denied_does_not_republish_or_invent_success(self):
        self.phone.wake.side_effect = core.Unavailable()
        await core.send_wifi(self.phone,self.job,self.file,'jpg',self.event,wait=0,background=True)
        self.assertEqual(self.events,['sending','saving','unknown'])
        await send.run(dict(self.job,check=True),self.event)
        await send.run(self.job,self.event)
        self.assertEqual(self.events[-2:],['unknown','unknown'])
        self.phone.wake.assert_awaited_once()
        self.assertEqual(self.phone.write.await_count,2)

    async def test_rejection_is_not_saved(self):
        async def reject():
            self.assertIn('Could not save',self.consume('deny'))
        self.phone.wake.side_effect = reject
        await send.run(self.job,self.event)
        self.assertEqual(self.events[-1],'failed')

    async def test_older_wrong_or_unreachable_receiver_cannot_bypass_heartbeat(self):
        for bundle,build in [(send.RECEIVER,'3'),('different','4'),(send.RECEIVER,'invalid')]:
            self.phone.command.return_value = dict(apps=[dict(bundleIdentifier=bundle,bundleVersion=build)])
            await send.run(self.job,self.event)
            self.assertEqual(self.events[-1],'blocked')
        self.phone.command.side_effect = core.Unavailable()
        await send.run(self.job,self.event)
        self.assertEqual(self.events[-1],'blocked')
        self.phone.write.assert_not_awaited()
        self.phone.wake.assert_not_awaited()

    async def test_usb_or_mixed_transport_refused_before_launch(self):
        self.mux.return_value = [SimpleNamespace(serial='test',connection_type=k) for k in ['USB','Network']]
        with self.assertRaises(send.Refused):
            await send.run(self.job,self.event)
        self.phone.command.assert_not_awaited()
        self.phone.write.assert_not_awaited()
        self.phone.wake.assert_not_awaited()


class Launch(unittest.IsolatedAsyncioTestCase):
    async def test_recheck_wifi_before_background_launch(self):
        phone = core.CoreDevice('test',send.RECEIVER,send.ROOT)
        phone.require_wifi = AsyncMock(side_effect=[None,core.Unavailable()])
        phone.command = AsyncMock()
        await phone.wake()
        phone.command.assert_awaited_once_with('device','process','launch','--device','test',
            '--no-activate','--background-content-fetching-enabled',send.RECEIVER,timeout=20)
        with self.assertRaises(core.Unavailable):
            await phone.wake()
        phone.command.assert_awaited_once()
