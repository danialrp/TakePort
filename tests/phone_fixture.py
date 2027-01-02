"""Test-only stand-in for the connection. No device discovery or network writes."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import json
import subprocess

from tests.test_send_photos import FakeAFC
import send_photos as send
import coredevice_send as core

BASE = Path(__file__).resolve().parent


class Phone(FakeAFC):
    async def rename(self, source, target):
        await super().rename(source, target)
        dest = self.path(target)
        meta = json.loads((dest / 'manifest.json').read_text())
        sample = BASE / meta['name']
        with (BASE / 'publications').open('a') as log:
            log.write(sample.name + '\n')
        mode = 'video' if meta['ext'] in ('mov','mp4','m4v') else 'photo'
        subprocess.run([BASE / 'inbox', self.root, mode, sample], check=True, stdout=subprocess.DEVNULL)
        if sample.name.startswith('lost-'):
            raise ConnectionError('Lost rename acknowledgement after simulated save')


def start():
    phone = Phone(BASE / 'receiver', 'pending')
    mux = phone.service.mux_device

    async def devices():
        return [mux]

    async def connect(serial, connection_type, autopair):
        assert serial == 'demo' and connection_type == 'Network' and not autopair
        return nullcontext(SimpleNamespace(paired=True,service=phone.service))

    async def vend(_, bundle, documents_only):
        assert bundle == 'com.danial.takeport.receiver' and documents_only
        return nullcontext(phone)

    async def foreground_only(self):
        return False

    core.CoreDevice.supports_background = foreground_only
    send.imp.BASE = BASE
    send.imp.STATE = BASE / "state"
    send.imp.list_devices = devices
    send.imp.create_using_usbmux = connect
    send.imp.HouseArrestService.create = vend
    send.main()


if __name__ == '__main__':
    start()
