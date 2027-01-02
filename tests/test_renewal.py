import asyncio
from contextlib import ExitStack
import fcntl
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

from hypothesis import given, strategies as st
from tools import renew_receiver as r


def personal():
    return dict(LocalProvision=True, IsXcodeManaged=True, TeamIdentifier=['team'],
                ProvisionedDevices=['phone'],
                Entitlements={'application-identifier': 'team.' + r.RECEIVER})


class Renewal(unittest.TestCase):
    def setUp(self):
        ctx = ExitStack()
        self.addCleanup(ctx.close)
        base = Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        self.data = base / 'renewal'
        self.data.mkdir()
        self.cache = base / 'cache'
        self.cache.mkdir()
        ctx.enter_context(patch.multiple(r, DATA=self.data, STATUS=self.data / 'status.json',
                                         APP=base / 'app', CACHES=[self.cache]))
        self.phone = Mock(serial='phone', require_wifi=AsyncMock(), listing=AsyncMock(return_value={}),
                          command=AsyncMock(side_effect=self.command))
        self.app = dict(bundleIdentifier=r.RECEIVER, builtByDeveloper=True, url='original',
                        version='1', bundleVersion='4')
        self.old = int(time.time()) + 100
        self.new = self.old + 7 * 86400
        self.state = dict(version=['1', '4'], expires=self.old, target=r.digest('phone:team'),
                          install=r.digest('original'), source=r.tree_hash(self.data))
        (self.data / self.state['source']).mkdir()
        self.build = ctx.enter_context(patch.object(r, 'build'))
        self.signed = ctx.enter_context(patch.object(r, 'signed', return_value=(['1', '4'], self.new)))

    def command(self, *args, **kw):
        if args[1] == 'info':
            self.assertEqual(args[-2:], ('--bundle-id', r.RECEIVER))
            return {'apps': [self.app]}
        self.assertEqual(args[:3], ('device', 'install', 'app'))
        self.app['url'] = 'replacement'
        return {'installedApplications': [{'bundleID': r.RECEIVER}]}

    def invoke(self):
        return asyncio.run(r.renew(self.state, self.phone, 'team'))

    def test_success_then_no_work(self):
        self.assertIn('Renewed', self.invoke())
        self.assertEqual(self.state['expires'], self.new)
        self.assertEqual(self.state['install'], r.digest('replacement'))
        self.assertEqual(self.invoke(), 'Current')
        self.assertEqual(self.phone.command.await_count, 4)
        self.assertEqual(self.phone.require_wifi.await_count, 4)
        self.build.assert_called_once()

    @given(st.integers(min_value=1, max_value=9999999))
    def test_never_contacts_phone_early(self, extra):
        with patch.object(r.time, 'time', return_value=self.old - r.WINDOW - extra):
            self.assertEqual(self.invoke(), 'Current')
        self.phone.require_wifi.assert_not_awaited()

    def test_cable_or_offline(self):
        self.phone.require_wifi.side_effect = r.Unavailable()
        with self.assertRaises(r.Unavailable):
            self.invoke()
        self.phone.command.assert_not_awaited()
        self.build.assert_not_called()

    def test_different_device_or_install(self):
        self.phone.serial = 'other'
        with self.assertRaises(r.Stop):
            self.invoke()
        self.phone.serial = 'phone'
        self.app['url'] = 'changed'
        with self.assertRaises(r.Stop):
            self.invoke()
        self.app['bundleVersion'] = '5'
        with self.assertRaises(r.Stop):
            self.invoke()
        self.build.assert_not_called()

    def test_busy_or_pending(self):
        for suffix in ['.ready', '.part', '.commit', '.working', '.payload', '.tpchunk', '.discard']:
            self.phone.listing.return_value = {'id' + suffix: {}}
            with self.assertRaises(r.Stop):
                self.invoke()
        self.phone.listing.return_value = {'receiver.json': {}}
        self.phone.read_json = AsyncMock(return_value={'time': time.time()})
        with self.assertRaises(r.Stop):
            self.invoke()
        self.build.assert_not_called()

    def test_sender_defers_install_and_reuses_build(self):
        self.build.side_effect = lambda *args: r.APP.mkdir()
        with (self.data.parent / 'receiver-install.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            with self.assertRaisesRegex(r.Stop, 'Sender busy'):
                self.invoke()
        self.assertEqual(self.state['expires'], self.old)
        self.invoke()
        self.build.assert_called_once()

    def test_same_expiry_rejected(self):
        self.signed.return_value = (self.state['version'], self.old)
        with self.assertRaises(r.Stop):
            self.invoke()
        self.assertEqual(self.phone.command.await_count, 1)
        self.assertEqual(self.state['expires'], self.old)

    def test_ambiguous_install_does_not_advance_expiry(self):
        self.phone.command.side_effect = [{'apps':[self.app]}] * 2 + [{}]
        with self.assertRaises(r.Stop):
            self.invoke()
        self.assertEqual(self.state['expires'], self.old)

    def test_changed_source(self):
        (self.data / self.state['source'] / 'change').touch()
        with self.assertRaises(r.Stop):
            self.invoke()
        self.build.assert_not_called()

    def test_profile_scope_and_recovery(self):
        target = self.cache / 'target.mobileprovision'
        other = self.cache / 'other.mobileprovision'
        target.write_bytes(b'one')
        other.write_bytes(b'two')
        def read(path):
            return personal() if path == target else dict(personal(), ProvisionedDevices=['other'])
        with patch.object(r, 'profile', side_effect=read), patch.object(r, 'expiry', return_value=self.old):
            with self.assertRaises(RuntimeError), r.refresh_cache('team', 'phone', self.old):
                self.assertFalse(target.exists())
                self.assertTrue(other.exists())
                raise RuntimeError('signing failed')
        self.assertEqual(target.read_bytes(), b'one')
        self.assertEqual(other.read_bytes(), b'two')

    def test_exact_profile(self):
        self.assertTrue(r.matches(personal(), 'team', 'phone'))
        for change in [dict(LocalProvision=False), dict(IsXcodeManaged=False), dict(TeamIdentifier=[]),
                       dict(ProvisionedDevices=['phone', 'other']), dict(Entitlements={})]:
            self.assertFalse(r.matches(dict(personal(), **change), 'team', 'phone'))

    def test_interrupted_build_and_new_cache_entry(self):
        held = self.data / 'held-0'
        held.mkdir()
        old = held / 'target.mobileprovision'
        old.write_bytes(b'previous')
        r.restore()
        actual = self.cache / old.name
        self.assertEqual(actual.read_bytes(), b'previous')
        with patch.object(r, 'profile', return_value=personal()), patch.object(r, 'expiry', return_value=self.old):
            with r.refresh_cache('team', 'phone', self.old):
                actual.write_bytes(b'new')
        self.assertEqual(actual.read_bytes(), b'new')
        self.assertEqual(next(held.glob('*.saved')).read_bytes(), b'previous')

    def test_phone_lost_after_install_requires_verification(self):
        self.phone.command.side_effect = [{'apps':[self.app]}] * 2 + [
            {'installedApplications':[{'bundleID':r.RECEIVER}]}, r.Unavailable()]
        with self.assertRaises(r.Unavailable):
            self.invoke()
        self.assertEqual(self.state['expires'], self.old)
        self.assertEqual(self.state['candidate'], self.new)

    def test_no_signature_attempt_if_idle_not_confirmed(self):
        self.phone.listing.side_effect = r.Unavailable()
        with self.assertRaises(r.Unavailable):
            self.invoke()
        self.build.assert_not_called()

    def test_transfer_cannot_start_during_install(self):
        import io
        import json
        import send_photos
        with patch.object(send_photos.imp, 'STATE', self.data.parent), \
                patch('sys.stdin', io.StringIO('{}')), patch('sys.stdout', io.StringIO()) as out, \
                patch.object(send_photos, 'run', AsyncMock()) as sender, \
                (self.data.parent / 'receiver-install.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            send_photos.main()
            sender.assert_not_awaited()
            self.assertEqual(json.loads(out.getvalue())['phase'], 'blocked')
