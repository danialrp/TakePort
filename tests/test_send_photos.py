import asyncio
import hashlib
from contextlib import nullcontext
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from hypothesis import given, strategies as st, settings

import send_photos as send


def job_for(p):
    s = p.stat()
    return dict(id=str(uuid4()).upper(), path=str(p), size=s.st_size, modified=s.st_mtime, inode=s.st_ino)


class FakeAFC:
    def __init__(self, folder, outcome='saved'):
        self.root = folder
        self.outcome = outcome
        self.service = SimpleNamespace(mux_device=SimpleNamespace(connection_type='Network', serial='demo'))
        self.ready()
        self.calls = []

    def ready(self, stamp=None):
        (self.root / 'receiver.json').write_text(json.dumps(dict(version=1, time=stamp or time.time())))

    def path(self, path):
        relative = Path(path).relative_to(send.ROOT)
        assert '..' not in relative.parts
        return self.root / relative

    async def exists(self, path):
        return self.path(path).exists()

    async def stat(self, path):
        p = self.path(path)
        kind = 'S_IFLNK' if p.is_symlink() else ('S_IFDIR' if p.is_dir() else 'S_IFREG')
        return dict(st_size=p.lstat().st_size, st_ifmt=kind)

    async def listdir(self, path):
        return [p.name for p in self.path(path).iterdir()]

    async def get_file_hash(self, path):
        return hashlib.sha1(self.path(path).read_bytes()).digest()

    async def get_file_contents(self, path):
        return self.path(path).read_bytes()

    async def set_file_contents(self, path, data):
        self.path(path).write_bytes(data)

    async def makedirs(self, path):
        self.path(path).mkdir()

    async def fopen(self, path, mode):
        return self.path(path).open(mode + 'b')

    async def fwrite(self, file, data):
        if self.outcome == 'disconnect':
            raise ConnectionError
        file.write(data)

    async def fclose(self, file):
        file.close()

    async def rm_single(self, path, force):
        assert not force
        target = self.path(path)
        target.rmdir() if target.is_dir() else target.unlink()

    async def rename(self, source, target):
        dest = self.path(target)
        self.path(source).rename(dest)
        self.calls.append(dest)
        if self.outcome == 'lost':
            raise ConnectionError
        if self.outcome in ('saved','failed'):
            dest.with_suffix('.json').write_text(json.dumps(dict(id=dest.stem, status=self.outcome)))


class Send(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.home / 'sample.mov'
        self.file.write_bytes(b'x' * (send.BLOCK + 17))
        self.job = job_for(self.file)
        self.root = self.home / 'TakePortInbox'
        self.root.mkdir()
        self.afc = FakeAFC(self.root)
        self.events = []

    def emit(self, phase, done=0, message=''):
        self.events.append((phase, done))

    def run_job(self, state='saved'):
        self.afc.outcome = state
        asyncio.run(send.transfer(self.afc, self.job, self.emit, 0))

    def test_cli_ambiguous_and_missing_app(self):
        import io
        async def simulate(job, emit, extend=None):
            emit('saving',job['size'])
            raise TimeoutError

        for call, phase in [(simulate,'unknown'),(send.AppNotInstalledError('not installed'),'blocked')]:
            out = io.StringIO()
            with patch.object(send,'run',AsyncMock(side_effect=call)), \
                    patch('sys.stdin',io.StringIO(json.dumps(self.job))), patch('sys.stdout',out):
                send.main()
            events = [json.loads(line) for line in out.getvalue().splitlines()]
            self.assertEqual(events[-1]['phase'],phase)
            self.assertNotIn(self.job['path'],out.getvalue())

    def test_wrong_receipt_and_existing_job(self):
        self.run_job('pending')
        self.afc.calls[0].with_suffix('.json').write_text(json.dumps(dict(id='wrong',status='saved')))
        with self.assertRaises(send.Refused):
            self.run_job()
        self.job['check'] = True
        with self.assertRaises(ValueError):
            self.run_job()
        self.assertNotIn('saved',[p for p, _ in self.events])

    @settings(max_examples=40, deadline=None)
    @given(st.binary(min_size=1,max_size=580), st.integers(min_value=1,max_value=63))
    def test_generated_chunk_boundaries(self, data, block):
        self.file.write_bytes(data)
        self.job = job_for(self.file)
        with patch.object(send, 'BLOCK',block):
            self.run_job()
        published = self.afc.calls[-1]
        meta = json.loads((published / 'manifest.json').read_text())
        self.assertEqual(meta['sha256'],hashlib.sha256(data).hexdigest())
        self.assertEqual((published / 'media.mov').read_bytes(),data)

    def test_stream_and_receipt(self):
        self.run_job()
        self.assertEqual(self.events, [('sending',send.BLOCK),('sending',self.job['size']),
                                       ('saving',self.job['size']),('saved',self.job['size'])])
        self.assertEqual((self.afc.calls[0] / 'media.mov').read_bytes(), self.file.read_bytes())

    def test_no_heartbeat(self):
        self.afc.ready(time.time() - 60)
        with self.assertRaises(send.Refused):
            self.run_job()
        self.assertFalse(self.afc.calls)

    def test_usb_rejected(self):
        self.afc.service.mux_device.connection_type = 'USB'
        with self.assertRaises(ConnectionError):
            self.run_job()

    def test_only_paired_network_receiver(self):
        (self.home / 'device.json').write_text('{"serial":"demo"}')
        phone = SimpleNamespace(paired=True, service=self.afc.service)
        with patch.object(send.imp,'BASE',self.home), patch.object(send.imp,'list_devices',AsyncMock()) as devices, \
                patch.object(send.imp,'create_using_usbmux',AsyncMock(return_value=nullcontext(phone))) as connect, \
                patch.object(send.imp.HouseArrestService,'create',AsyncMock(return_value=nullcontext(self.afc))) as vend:
            devices.return_value = [SimpleNamespace(serial='demo',connection_type='USB'),
                                    SimpleNamespace(serial='other',connection_type='Network')]
            with self.assertRaises(send.Refused):
                asyncio.run(send.run(self.job, self.emit))
            connect.assert_not_awaited()
            devices.return_value.append(self.afc.service.mux_device)
            phone.paired = False
            with self.assertRaises(send.Refused):
                asyncio.run(send.run(self.job, self.emit))
            vend.assert_not_awaited()
            phone.paired = True
            asyncio.run(send.run(self.job, self.emit))
            connect.assert_awaited_with(serial='demo',connection_type='Network',autopair=False)
            vend.assert_awaited_once_with(phone, 'com.danial.takeport.receiver', documents_only=True)

    def test_changed_and_symlink(self):
        self.file.write_bytes(b'changed')
        with self.assertRaises(send.Refused):
            self.run_job()
        link = self.home / 'link.jpg'
        link.symlink_to(self.file)
        self.job = job_for(link)
        with self.assertRaises(OSError):
            self.run_job()
        self.assertEqual(list(self.root.iterdir()), [self.root / 'receiver.json'])

    def test_disconnect_before_publish(self):
        with self.assertRaises(ConnectionError):
            self.run_job('disconnect')
        self.assertEqual(list(self.root.iterdir()), [self.root / 'receiver.json'])
        self.assertTrue(self.file.exists())

    def test_lost_reply_only_recheck(self):
        self.run_job('lost')
        self.assertEqual(self.events[-1][0], 'unknown')
        self.job['check'] = True
        self.run_job()
        self.assertEqual(self.events[-1][0], 'unknown')
        reply = self.afc.calls[0].with_suffix('.json')
        reply.write_text(json.dumps(dict(id=self.job['id'],status='saved')))
        self.run_job()
        self.assertEqual(self.events[-1][0], 'saved')
        self.assertEqual(len(self.afc.calls),1)

    def test_failed_receipt(self):
        self.run_job('failed')
        self.assertEqual(self.events[-1][0], 'failed')

    @settings(max_examples=60, deadline=None)
    @given(st.text(max_size=72))
    def test_only_canonical_uuid(self, raw):
        with self.assertRaises(ValueError):
            send.validate(dict(self.job,id='../' + raw))

    @unittest.skipUnless(shutil.which('swiftc') and shutil.which('ffmpeg'), 'Requires Swift and ffmpeg')
    def test_wire_contract_real_swift_inbox(self):
        harness = self.home / 'inbox'
        subprocess.run(['swiftc','ios/Inbox.swift','tests/InboxHarness.swift','-o',harness],check=True)
        for mode, ext in [('photo','png'),('video','mp4'),('deny','png'),('corrupt','png')]:
            with self.subTest(mode=mode):
                src = self.home / (mode + ' sample.' + ext)
                subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','color=blue:s=64x64',
                                '-frames:v','2' if ext=='mp4' else '1',src],check=True)
                self.job = job_for(src)
                self.afc.ready()
                self.run_job('pending')
                self.assertEqual(self.events[-1][0], 'unknown')
                if mode == 'corrupt':
                    (self.afc.calls[-1] / 'media.png').write_bytes(b'0' * self.job['size'])
                result = subprocess.check_output([harness,self.root,mode,src], text=True)
                self.assertTrue(result.startswith('0 ' if mode == 'corrupt' else '1 '))
                self.job['check'] = True
                self.run_job()
                self.assertEqual(self.events[-1][0], 'failed' if mode in ('deny','corrupt') else 'saved')
                self.assertTrue(src.exists())

    def test_link_loss_and_explicit_resume(self):
        write = self.afc.fwrite

        async def cut(file, data):
            if file.tell():
                raise ConnectionError
            await write(file, data)

        with patch.object(self.afc,'fwrite',side_effect=cut), patch.object(self.afc,'rm_single',side_effect=ConnectionError):
            with self.assertRaises(ConnectionError):
                self.run_job()
        self.assertFalse(self.afc.calls)
        with patch.object(self.afc,'fwrite',wraps=write) as sent:
            self.run_job()
        self.assertEqual([len(c.args[1]) for c in sent.await_args_list], [17])
        self.assertEqual((self.afc.calls[0] / 'media.mov').read_bytes(), self.file.read_bytes())
        self.assertEqual(self.events[-1][0], 'saved')

    @settings(max_examples=45,deadline=None)
    @given(st.binary(min_size=1,max_size=8192),st.integers(min_value=0,max_value=8192))
    def test_resume_boundaries(self, data, start):
        self.file.write_bytes(data)
        self.job = job_for(self.file)
        part = self.root / (self.job['id'] + '.part')
        part.mkdir()
        (part / 'media.mov').write_bytes(data[:start])
        with patch.object(self.afc,'fwrite',wraps=self.afc.fwrite) as writes:
            self.run_job()
        self.assertEqual(b''.join(c.args[1] for c in writes.await_args_list), data[start:])
        ready = self.afc.calls[-1]
        self.assertEqual((ready / 'media.mov').read_bytes(),data)
        self.assertEqual(json.loads((ready / 'manifest.json').read_text())['sha256'],hashlib.sha256(data).hexdigest())

    def test_resume_refuses_corrupt_foreign_partial(self):
        part = self.root / (self.job['id'] + '.part')
        part.mkdir()
        f = part / 'media.mov'
        f.write_bytes(b'wrong')
        with self.assertRaises(send.Refused):
            self.run_job()
        self.assertEqual(f.read_bytes(),b'wrong')
        f.unlink()
        f.symlink_to(self.file)
        with self.assertRaises(send.Refused):
            self.run_job()
        self.assertTrue(f.is_symlink())
        (part / 'unrelated').write_bytes(b'keep')
        with self.assertRaises(send.Refused):
            self.run_job()
        self.assertFalse(self.afc.calls)
        self.assertEqual((part / 'unrelated').read_bytes(),b'keep')

    def test_resume_full_staged_file(self):
        part = self.root / (self.job['id'] + '.part')
        part.mkdir()
        data = self.file.read_bytes()
        (part / 'media.mov').write_bytes(data)
        expected = dict(id=self.job['id'], name=self.file.name, size=len(data),ext='mov',
                        sha256=hashlib.sha256(data).hexdigest())
        (part / 'manifest.json').write_text(json.dumps(expected))
        with patch.object(self.afc,'fwrite',side_effect=AssertionError), patch.object(self.afc,'set_file_contents',side_effect=AssertionError):
            self.run_job()
        self.assertEqual(self.events[-1][0],'saved')

    def test_heartbeat_absent_malformed_or_wrong_version(self):
        marker = self.root / 'receiver.json'
        marker.unlink()
        with self.assertRaises(send.Refused):
            self.run_job()
        for raw in ('[]','{}','{"version": 0}', 'x' * 4097):
            marker.write_text(raw)
            with self.assertRaises((ValueError,send.Refused)):
                self.run_job()
        self.assertFalse(self.afc.calls)

    def test_wrong_service_device(self):
        (self.home / 'device.json').write_text('{"serial":"demo"}')
        real = SimpleNamespace(serial='demo', connection_type='Network')
        phone = SimpleNamespace(paired=True,service=SimpleNamespace(mux_device=real))
        self.afc.service.mux_device.serial = 'different'
        with patch.object(send.imp,'BASE',self.home), patch.object(send.imp,'list_devices',AsyncMock(return_value=[real])), \
                patch.object(send.imp,'create_using_usbmux',AsyncMock(return_value=nullcontext(phone))), \
                patch.object(send.imp.HouseArrestService,'create',AsyncMock(return_value=nullcontext(self.afc))):
            with self.assertRaises(send.Refused):
                asyncio.run(send.run(self.job, self.emit))
        self.assertFalse(self.afc.calls)

    def test_modified_during_upload_never_publishes(self):
        write = self.afc.fwrite

        async def mutate(file, data):
            await write(file, data)
            with self.file.open('ab') as src:
                src.write(b'+')

        with patch.object(self.afc,'fwrite',side_effect=mutate):
            with self.assertRaises(send.Refused):
                self.run_job()
        self.assertFalse(self.afc.calls)

    def test_short_device_write_never_publishes(self):
        async def short(file, data):
            file.write(data[:-1])

        with patch.object(self.afc,'fwrite',side_effect=short):
            with self.assertRaises(send.Refused):
                self.run_job()
        self.assertFalse(self.afc.calls)

    def test_malformed_receipt_after_publish_is_uncertain(self):
        rename = self.afc.rename

        async def malformed(source,target):
            await rename(source,target)
            self.afc.calls[0].with_suffix('.json').write_text('{"id":')

        with patch.object(self.afc,'rename',side_effect=malformed):
            self.run_job()
        self.assertEqual(self.events[-1][0],'unknown')
        self.assertEqual(len(self.afc.calls),1)

    def test_validation_filters(self):
        for name in ('/a/.hidden.mov','/a/file.txt','/a/a:b.mov','relative.mp4','/a/line\nbreak.jpg'):
            with self.assertRaises(send.Refused):
                send.validate(dict(self.job,path=name))
        for ext in send.FORMATS:
            self.assertEqual(send.validate(dict(self.job,path='/tmp/Name.'+ext.upper()))[1],ext)

    def test_invalid_uuid_and_staging_layouts(self):
        with self.assertRaises(ValueError):
            send.validate(dict(self.job,id=self.job['id'].replace('-','')))
        part = self.root / (self.job['id'] + '.part')
        part.write_bytes(b'other')
        with self.assertRaises(send.Refused):
            self.run_job()
        self.assertEqual(part.read_bytes(),b'other')
        part.unlink()
        part.mkdir()
        meta = part / 'manifest.json'
        meta.write_text('{}')
        with self.assertRaises(send.Refused):
            self.run_job()
        (part / 'media.mov').write_bytes(self.file.read_bytes())
        with self.assertRaises(send.Refused):
            self.run_job()
        self.assertEqual(meta.read_text(),'{}')
        self.assertFalse(self.afc.calls)

    def test_unexpected_eof_at_each_stage(self):
        import os
        for resume in (False, True):
            self.file.write_bytes(b'abcde')
            self.job = job_for(self.file)
            if resume:
                part = self.root / (self.job['id'] + '.part')
                part.mkdir()
                (part/'media.mov').write_bytes(b'ab')
            actual_stat = os.fstat

            def truncate_after_open(fd):
                info = actual_stat(fd)
                if info.st_ino == self.job['inode']:
                    self.file.write_bytes(b'')
                return info

            with patch.object(send.os,'fstat',side_effect=truncate_after_open):
                with self.assertRaisesRegex(send.Refused,'File changed'):
                    self.run_job()
        self.assertFalse(self.afc.calls)

    def test_delayed_receipt_and_invalid_status(self):
        result = self.root / (self.job['id'] + '.json')
        async def delay(_):
            result.write_text(json.dumps(dict(id=self.job['id'],status='saved')))
        with patch.object(send.asyncio,'sleep',side_effect=delay):
            asyncio.run(send.receipt(self.afc,self.job,self.emit,3))
        self.assertEqual(self.events[-1][0],'saved')
        result.write_text(json.dumps(dict(id=self.job['id'],status='sent')))
        with self.assertRaises(ValueError):
            asyncio.run(send.receipt(self.afc,self.job,self.emit,0))

    def test_subprocess_reporting_and_close_failure(self):
        import io
        async def success(job, emit, extend=None):
            emit('saving',job['size'])
            emit('saved',job['size'])

        async def lost_on_close(job, emit, extend=None):
            await success(job,emit)
            raise ConnectionError('late failure')

        for action in (success,lost_on_close,send.Refused('Offline')):
            with patch.object(send,'run',AsyncMock(side_effect=action)), \
                    patch('sys.stdin',io.StringIO(json.dumps(self.job))), patch('sys.stdout',io.StringIO()) as out:
                send.main()
            phases = [json.loads(s)['phase'] for s in out.getvalue().splitlines()]
            self.assertEqual(phases,['blocked'] if isinstance(action,send.Refused) else ['saving','saved'])

    def test_invalid_cli_input_never_contacts_device(self):
        import io
        import runpy
        with patch.object(send.imp,'list_devices',AsyncMock()) as devices, \
                patch('sys.stdin',io.StringIO('bad input')), patch('sys.stdout',io.StringIO()) as out:
            runpy.run_path(str(Path(send.__file__)),run_name='__main__')
        devices.assert_not_awaited()
        self.assertEqual(json.loads(out.getvalue())['phase'],'blocked')
