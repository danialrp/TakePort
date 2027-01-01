import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import subprocess
import unittest
from unittest.mock import AsyncMock, patch

import coredevice_send as core
import send_photos as send
from tests.test_send_photos import job_for


class WiFi(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.home/'Test image.HEIC'
        self.file.write_bytes(b'picture')
        self.job = job_for(self.file)
        self.phone = core.CoreDevice('demo',send.RECEIVER,send.ROOT)
        self.arrivals = []
        self.root = self.home/'receiver'
        self.root.mkdir()
        self.phone.listing = self.listing
        self.phone.read_json = self.read_json
        self.phone.write = self.write

    async def listing(self):
        return {p.name:dict(metadata=dict(size=p.stat().st_size)) for p in self.root.iterdir()}

    async def read_json(self,name,listing):
        return json.loads((self.root/name).read_bytes())

    async def write(self,src,name,timeout):
        self.arrivals.append(name)
        (self.root/name).write_bytes(src.read_bytes())

    async def test_device_guards(self):
        with patch.object(core.imp,'list_devices',AsyncMock(return_value=[])) as mux:
            self.phone.command=AsyncMock()
            for udid,transport,trust in [('other','localNetwork','paired'),('demo','wired','paired'),('demo','localNetwork','unpaired'),('demo','localNetwork','paired')]:
                self.phone.command.return_value={'devices':[{'hardwareProperties':{'udid':udid},'connectionProperties':{'transportType':transport,'pairingState':trust}}]}
                if udid=='demo' and transport=='localNetwork' and trust=='paired':
                    await self.phone.require_wifi()
                else:
                    with self.assertRaises(core.Unavailable):
                        await self.phone.require_wifi()
            mux.return_value=[SimpleNamespace(serial='demo',connection_type='USB')]
            with self.assertRaises(core.Unavailable):
                await self.phone.require_wifi()

    async def test_native_inbox_protocol_and_no_replay(self):
        exe=self.home/'inbox'
        subprocess.run(['swiftc','ios/Inbox.swift','tests/InboxHarness.swift','-o',exe],check=True)
        def receive():
            return subprocess.check_output([exe,self.root,'photo',self.file],text=True)
        self.assertIn('0 empty',receive())
        result=[]
        async def deliver(src,name,timeout):
            await self.write(src,name,timeout)
            if name.endswith('.payload'):
                self.assertIn('0 empty',receive())
            else:
                self.assertIn('1 Saved to Photos',receive())
        self.phone.write=deliver
        def emit(phase,*args,**kwargs):result.append(phase)
        with patch.object(send.imp,'BASE',self.home),patch.object(core.imp,'list_devices',AsyncMock(return_value=[])),patch.object(core,'CoreDevice',return_value=self.phone):
            (self.home/'device.json').write_text('{"serial":"demo"}')
            await send.run(self.job,emit)
            self.assertEqual(result,['sending','saving','saved'])
            await send.run(dict(self.job,check=True),emit)
            self.assertEqual(result[-1],'saved')
            await send.run(self.job,emit)
            self.assertEqual(result[-1],'unknown')
            self.assertEqual(len(self.arrivals),2)
            self.assertIn('0 empty',receive())

    async def test_disabled_or_old_receiver(self):
        import time
        results=[]
        for data in (None,dict(version=1,time=time.time()),dict(version=1,time=0,direct=True)):
            if data:
                (self.root/'receiver.json').write_text(json.dumps(data))
            await core.send_wifi(self.phone,self.job,self.file,'heic',lambda p,**kw:results.append(p),0)
            self.assertEqual(results[-1],'blocked')
            self.assertEqual(self.arrivals,[])

    async def test_incomplete_payload_never_published(self):
        import time
        (self.root/'receiver.json').write_text(json.dumps(dict(version=1,time=time.time(),direct=True)))
        async def truncate(src,name,timeout):
            await self.write(src,name,timeout)
            (self.root/name).write_bytes(b'x')
        self.phone.write=truncate
        events=[]
        await core.send_wifi(self.phone,self.job,self.file,'heic',lambda p,*a,**kw:events.append(p),0)
        self.assertEqual(events,['sending','blocked'])
        self.assertEqual(self.arrivals,[self.job['id']+'.payload'])

    async def test_lost_commit_ack_check_is_read_only(self):
        import time
        (self.root/'receiver.json').write_text(json.dumps(dict(version=1,time=time.time(),direct=True)))
        async def lose_ack(src,name,timeout):
            await self.write(src,name,timeout)
            if name.endswith('.commit'):
                raise TimeoutError()
        self.phone.write=lose_ack
        events=[]
        def emit(p,*a,**kw):
            events.append(p)
        await core.send_wifi(self.phone,self.job,self.file,'heic',emit,0)
        self.assertEqual(events,['sending','saving','unknown'])
        for uid,expected in [('wrong','unknown'),(self.job['id'],'saved')]:
            (self.root/(self.job['id']+'.json')).write_text(json.dumps(dict(id=uid,status='saved')))
            await core.send_wifi(self.phone,dict(self.job,check=True),self.file,'heic',emit,0)
            self.assertEqual(events[-1],expected)
        self.assertEqual(len(self.arrivals),2)

    async def test_changed_file_never_committed(self):
        import time
        (self.root/'receiver.json').write_text(json.dumps(dict(version=1,time=time.time(),direct=True)))
        with self.assertRaises(core.Unavailable):
            core.fingerprint(self.file, dict(self.job, inode=self.job['inode']+1))
        async def change(src, name, timeout):
            await self.write(src, name, timeout)
            src.write_bytes(b'replaced')
        self.phone.write = change
        events = []
        await core.send_wifi(self.phone, self.job, self.file, 'heic', lambda p,*a,**kw: events.append(p), 0)
        self.assertEqual(events, ['sending','blocked'])
        self.assertEqual(self.arrivals, [self.job['id']+'.payload'])

    async def test_delayed_rejection_and_status_only(self):
        import time
        (self.root/'receiver.json').write_text(json.dumps(dict(version=1,time=time.time(),direct=True)))
        events = []
        def emit(phase, *args, **kwargs):
            events.append(phase)
        async def reject(_):
            (self.root/(self.job['id']+'.json')).write_text(json.dumps(dict(id=self.job['id'],status='failed')))
        await core.send_wifi(self.phone, dict(self.job,check=True), self.file, 'heic', emit)
        self.assertEqual(self.arrivals, [])
        with patch.object(core.asyncio, 'sleep', reject):
            await core.send_wifi(self.phone, self.job, self.file, 'heic', emit, 1)
        self.assertEqual(events, ['unknown','sending','saving','failed'])

    async def test_nonfinal_receipt_cannot_mark_saved(self):
        events = []
        (self.root/(self.job['id']+'.json')).write_text(json.dumps(dict(id=self.job['id'],status='pending')))
        await core.send_wifi(self.phone, dict(self.job, check=True), self.file, 'heic',
                             lambda phase,*a,**kw: events.append(phase))
        self.assertEqual(events, ['unknown'])
        self.assertEqual(self.arrivals, [])

    async def test_missing_serial_and_sender_deadline(self):
        import time
        (self.root/'receiver.json').write_text(json.dumps(dict(version=1,time=time.time(),direct=True)))
        config = self.home/'device.json'
        deadlines = []
        with patch.object(send.imp, 'BASE', self.home), patch.object(core.imp, 'list_devices', AsyncMock(return_value=[])), patch.object(core,'CoreDevice',return_value=self.phone):
            config.write_text('{"serial":""}')
            with self.assertRaises(send.Refused):
                await send.run(self.job)
            config.write_text('{"serial":"demo"}')
            self.phone.write = AsyncMock(side_effect=core.Unavailable())
            await send.run(self.job, lambda *args:None, deadlines.append)
        self.assertEqual(len(deadlines), 2)
        self.assertGreater(min(deadlines), 1800)


class DeviceCommands(unittest.IsolatedAsyncioTestCase):
    async def test_guard_each_operation_and_restrict_container(self):
        phone = core.CoreDevice('test', send.RECEIVER, send.ROOT)
        phone.require_wifi = AsyncMock()
        reply = dict(name='receiver.json',resources=dict(isSymbolicLink=False,isDirectory=False),metadata=dict(size=2))
        async def command(*args, timeout):
            self.assertEqual(args[3:9], ('--device','test','--domain-type','appDataContainer','--domain-identifier',send.RECEIVER))
            if args[1:3] == ('info','files'):
                self.assertEqual(args[9:], ('--subdirectory',phone.root,'--no-recurse'))
                return dict(files=[reply])
            if args[1:3] == ('copy','from'):
                self.assertEqual(args[10],phone.root+'/receiver.json')
                Path(args[-1]).write_text('{}')
            else:
                self.assertEqual(args[1:3],('copy','to'))
                self.assertEqual(args[-1],phone.root+'/sample.payload')
        phone.command = command
        listing = await phone.listing()
        self.assertEqual(await phone.read_json('receiver.json', listing), {})
        await phone.write('local','sample.payload',12)
        self.assertEqual(phone.require_wifi.await_count,3)

    async def test_refuse_links_directories_and_growing_receipts(self):
        phone = core.CoreDevice('test', send.RECEIVER, send.ROOT)
        async def oversized(*args, **kwargs):
            Path(args[-1]).write_bytes(b' ' * 4097)
        phone.files = AsyncMock(side_effect=oversized)
        for symlink,folder,size in [(True,False,3),(False,True,3),(False,False,0),(False,False,4097),(False,False,2)]:
            info = dict(resources=dict(isSymbolicLink=symlink,isDirectory=folder),metadata=dict(size=size))
            with self.assertRaises(core.Unavailable):
                await phone.read_json('status', {'status':info})
        self.assertEqual(phone.files.await_count,1)

    async def test_command_result_failure_and_timeout_cleanup(self):
        from unittest.mock import Mock
        phone = core.CoreDevice('test', send.RECEIVER, send.ROOT)
        proc = SimpleNamespace(returncode=0,communicate=AsyncMock(return_value=(b'{"result":{"devices":[]}}',None)),kill=Mock(),wait=AsyncMock())
        with patch.object(asyncio,'create_subprocess_exec',AsyncMock(return_value=proc)) as start:
            self.assertEqual(await phone.command('list','devices'),dict(devices=[]))
            self.assertEqual(start.call_args.args[:4],('/usr/bin/xcrun','devicectl','list','devices'))
            proc.returncode = 1
            with self.assertRaises(core.Unavailable):
                await phone.command('list','devices')
            proc.returncode = None
            proc.communicate.side_effect = TimeoutError()
            with self.assertRaises(TimeoutError):
                await phone.command('list','devices')
            proc.kill.assert_called_once()
            proc.wait.assert_awaited_once()
