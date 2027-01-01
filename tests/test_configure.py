import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

from tools import configure as setup


class Profile(IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root/'device.example.json').write_text('{"serial":"","apps":{}}')
        self.config = self.root/'device.json'
        self.devices = [SimpleNamespace(serial='demo', connection_type='Network')]
        self.enterContext(patch.object(setup,'list_devices',AsyncMock(return_value=self.devices)))
        context = MagicMock()
        self.phone = context.__aenter__.return_value
        self.phone.paired = True
        self.phone.service.mux_device.connection_type = 'Network'
        self.connect = self.enterContext(patch.object(setup,'create_using_usbmux',AsyncMock(return_value=context)))

    async def test_check_and_private_creation(self):
        await setup.configure(self.root,True)
        self.assertFalse(self.config.exists())
        await setup.configure(self.root,False)
        self.connect.assert_awaited_with(serial='demo',connection_type='Network',autopair=False)
        self.assertEqual(self.config.stat().st_mode & 0o777,0o600)
        self.assertEqual(json.loads(self.config.read_text())['serial'],'demo')
        with self.assertRaises(FileExistsError):
            await setup.configure(self.root,False)
        self.devices[0].serial='different'
        with self.assertRaises(ValueError):
            await setup.configure(self.root,True)

    async def test_no_usb_or_ambiguous_selection(self):
        self.devices.append(SimpleNamespace(serial='other',connection_type='Network'))
        with self.assertRaises(ValueError):
            await setup.configure(self.root,False)
        for dev in self.devices:
            dev.connection_type='USB'
        with self.assertRaises(ValueError):
            await setup.configure(self.root,False)
        self.assertFalse(self.config.exists())
        self.connect.assert_not_awaited()

    async def test_unpaired_or_wrong_transport(self):
        self.phone.paired=False
        with self.assertRaises(ValueError):
            await setup.configure(self.root,False)
        self.phone.paired=True
        self.phone.service.mux_device.connection_type='USB'
        with self.assertRaises(ValueError):
            await setup.configure(self.root,False)
        self.assertFalse(self.config.exists())
