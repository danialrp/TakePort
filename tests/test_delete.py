import fcntl
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from hypothesis import given, strategies as st
import delete_clip as d
import importer as imp
from test_importer import Phone


class Delete(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / 'state'
        self.state.mkdir()
        self.addCleanup(os.umask, os.umask(0o077))
        (self.root / 'device.json').write_text('{"serial":"test"}')
        for mod in (imp, d):
            self.enterContext(patch.multiple(mod, BASE=self.root, STATE=self.state))
        self.session = MagicMock()
        self.connector = AsyncMock(return_value=self.session)
        self.enterContext(patch.object(d, 'create_using_usbmux', self.connector))
        self.phone = self.session.__aenter__.return_value
        self.phone.paired = True
        self.phone.service.mux_device.connection_type = 'Network'
        self.files = Phone(b'test video')
        self.files.service = MagicMock()
        self.files.service.mux_device.connection_type = 'Network'
        self.files.rm_single = AsyncMock(return_value=True)
        self.files.exists = AsyncMock(return_value=False)
        self.files.listdir = AsyncMock(return_value=['keep.mov'])
        context = MagicMock()
        context.__aenter__.return_value = self.files
        self.open_app = self.enterContext(patch.object(d.HouseArrestService, 'create', AsyncMock(return_value=context)))
        self.configure()

    def configure(self, app='MoviePro', path='/Documents/QA take.mov'):
        bundle = next(b for b, a in imp.APPS.items() if a == app)
        key = imp.key_for('test', bundle, path, self.files.info)
        self.row = dict(id=key, bundle=bundle, app=app, path=path, name=Path(path).name, size=len(self.files.data))
        self.keep = dict(self.row, id='b'*64, name='keep.mov', path='/Documents/keep.mov')
        self.args = ['--confirmed-iphone-delete', key, app, path]
        self.catalog = self.state / 'clips.json'
        imp.write_json('clips.json', [self.row, self.keep])
        self.initial = self.catalog.read_bytes()

    def blocked(self, status=2):
        self.assertEqual(d.main(self.args), status)
        self.files.rm_single.assert_not_awaited()
        self.assertEqual(self.initial, self.catalog.read_bytes())

    def test_both_apps_select_one_and_preserve_mac(self):
        local = self.root / 'QA take.mov'
        history = self.state / 'history.json'
        local.write_bytes(self.files.data)
        history.write_text('[]')
        for app in imp.APPS.values():
            with self.subTest(app=app):
                self.configure(app)
                self.files.rm_single.reset_mock()
                with d.store.locked(self.state) as folder:
                    cached = folder/(self.row['id']+'.mov')
                    partial = folder/(self.row['id']+'.part')
                    other = folder/(self.keep['id']+'.mov')
                    for file in (cached,partial,other):
                        file.write_bytes(self.files.data)
                self.assertEqual(d.main(self.args), 0)
                self.assertFalse(cached.exists() or partial.exists())
                self.assertEqual(other.read_bytes(),self.files.data)
                self.connector.assert_awaited_with(serial='test', connection_type='Network', autopair=False)
                self.open_app.assert_awaited_with(self.phone, self.row['bundle'], documents_only=True)
                self.files.rm_single.assert_awaited_once_with(self.row['path'], force=False)
                self.assertEqual(json.loads(self.catalog.read_text()), [self.keep])
                self.assertEqual(local.read_bytes(), self.files.data)
                self.assertEqual(history.read_text(), '[]')
                self.assertEqual(d.main(self.args), 2)
                self.assertEqual(self.files.rm_single.await_count, 1)

    def test_no_implicit_or_duplicate_selection(self):
        for args in [[], self.args[1:], ['--delete']+self.args[1:], self.args+['other']]:
            self.assertEqual(d.main(args), 2)
        imp.write_json('clips.json', [self.row, self.row])
        self.assertEqual(d.main(self.args), 2)
        self.connector.assert_not_awaited()

    @given(st.text(max_size=100))
    def test_changed_argument(self, value):
        for i in range(1,4):
            args = self.args[1:]
            if value != args[i-1]:
                args[i-1] = value
                with self.assertRaises(d.Refused):
                    d.selection([self.row], *args)

    @given(st.integers(min_value=1,max_value=10**8))
    def test_changed_version(self, delta):
        for attr in ('st_mtime','st_birthtime','st_size'):
            info = self.files.info.copy()
            info[attr] += delta if attr == 'st_size' else timedelta(seconds=delta)
            with self.assertRaises(d.Refused):
                d.check_file('test', self.row, info)

    def test_unsafe_paths(self):
        for path in ['/clip.mov','/Documents/../a.mov','/Documents/.Trash/a.mov',
                     '/Documents//a.mov','/Documents/a.txt','/Documents/a\0b.mov']:
            self.configure(path=path)
            self.blocked()
        self.connector.assert_not_awaited()

    def test_queued_busy_and_unpaired(self):
        request = self.state / ('request-'+self.row['id'])
        request.touch()
        self.blocked()
        request.unlink()
        with (self.state/'lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            (self.state/'progress.json').touch()
            self.blocked(3)
        self.connector.assert_not_awaited()
        self.phone.paired = False
        self.blocked()

    def test_usb_guard_at_both_layers(self):
        self.files.service.mux_device.connection_type = 'USB'
        self.blocked(5)
        self.phone.service.mux_device.connection_type = 'USB'
        self.blocked(5)

    def test_symlink_parent_and_file(self):
        self.files.info['st_ifmt'] = 'S_IFLNK'
        self.blocked()
        self.configure(path='/Documents/Videos/clip.mov')
        self.blocked()

    def test_unfinished_and_recent(self):
        self.files.data = b'xx'+bytes.fromhex('0000000877696465')
        self.blocked()
        self.files.info['st_mtime'] = datetime.now()
        self.configure()
        self.blocked()

    def test_change_during_confirmation(self):
        info = self.files.info
        self.files.stat = AsyncMock(side_effect=[info, dict(info,st_size=42)])
        self.blocked()

    def test_disconnect_and_verification_never_retry(self):
        for exists, listing in [(ConnectionError(), []), (True, []), (False, [self.row['name']])]:
            self.files.exists = AsyncMock(side_effect=[exists])
            self.files.listdir = AsyncMock(return_value=listing)
            self.files.rm_single.reset_mock()
            self.assertEqual(d.main(self.args), 4)
            self.files.rm_single.assert_awaited_once()
            self.assertEqual(self.initial, self.catalog.read_bytes())
            self.assertEqual({p.name for p in self.state.iterdir()}, {'lock','clips.json'})

    def test_queued_during_second_check(self):
        async def queue(_seconds):
            (self.state / ('request-'+self.row['id'])).touch()
        with patch.object(d.asyncio, 'sleep', queue):
            self.blocked()

    def test_nested_file_and_device_refusal(self):
        self.configure(path='/Documents/folder/demo.mp4')
        self.files.stat = AsyncMock(side_effect=[{'st_ifmt':'S_IFDIR'}, self.files.info, self.files.info])
        self.files.rm_single.return_value = False
        self.assertEqual(d.main(self.args), 4)
        self.files.rm_single.assert_awaited_once_with(self.row['path'], force=False)
        self.assertEqual(self.initial, self.catalog.read_bytes())

    def test_uncertain_if_catalog_update_fails(self):
        with patch.object(d, 'write_json', side_effect=OSError()):
            self.assertEqual(d.main(self.args), 4)
        self.files.rm_single.assert_awaited_once()
        self.assertEqual(self.initial, self.catalog.read_bytes())

    def test_scan_ends_while_waiting(self):
        original = fcntl.flock
        calls = []
        def once(*args):
            if not args[1] & fcntl.LOCK_NB:
                return original(*args)  # Separate blocking preview-store lock.
            calls.append(args)
            if len(calls) == 1:
                raise BlockingIOError()
            return original(*args)
        with patch.object(d.fcntl, 'flock', once):
            self.assertEqual(d.main(self.args), 0)
        self.assertEqual(len(calls), 2)
        self.files.rm_single.assert_awaited_once()
