"""Create the local device profile from one trusted, Wi-Fi-visible iPhone."""
import argparse
import asyncio
import json
import os
from pathlib import Path

from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.usbmux import list_devices

ROOT = Path(__file__).resolve().parents[1]


async def paired_device():
    devices = {d.serial for d in await list_devices() if d.connection_type == 'Network' and d.serial}
    if len(devices) != 1:
        raise ValueError('Make exactly one paired iPhone visible over Wi-Fi and try again.')
    serial = devices.pop()
    async with await create_using_usbmux(
        serial=serial, connection_type='Network', autopair=False
    ) as phone:
        if not phone.paired or phone.service.mux_device.connection_type != 'Network':
            raise ValueError('Unlock the iPhone and check the Finder trust and Wi-Fi settings.')
    return serial


async def configure(root, check_only):
    target = root / 'device.json'
    if not check_only and (target.exists() or target.is_symlink()):
        raise FileExistsError('A device profile already exists. Use --check to verify it.')
    serial = await asyncio.wait_for(paired_device(), timeout=25)
    if check_only:
        if target.exists() and json.loads(target.read_text()).get('serial') != serial:
            raise ValueError('The visible device does not match the saved profile.')
        return
    config = json.loads((root/'device.example.json').read_text())
    config['serial'] = serial
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as out:
        json.dump(config, out, indent=2)
        out.write('\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Check Wi-Fi pairing without writing files')
    args = parser.parse_args()
    try:
        asyncio.run(configure(ROOT, args.check))
    except (ValueError, FileExistsError) as error:
        raise SystemExit(str(error)) from None
    except Exception as error:
        raise SystemExit(f'Wi-Fi check failed ({type(error).__name__}). Check Finder and retry.') from None
    print('Wi-Fi pairing verified.' if args.check else 'Private device.json created.')
