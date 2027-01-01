"""Compare the recorded imports with source media through Wi-Fi, read-only."""
import asyncio
import json
import sqlite3
from pathlib import Path
from importer import (BASE, STATE, DEFAULT_ROOT, APPS, create_using_usbmux,
                      HouseArrestService, scan, checksum, key_for, verify)


async def audit():
    serial = json.loads((BASE/'device.json').read_text())['serial']
    db = sqlite3.connect(f'file:{STATE}/history.sqlite?mode=ro', uri=True)
    count = total = skipped = 0
    trashed = json.loads((STATE/'trashed.json').read_text()) if (STATE/'trashed.json').exists() else {}
    async with await create_using_usbmux(serial=serial, connection_type='Network', autopair=False) as phone:
        print('Wi-Fi enabled:',await phone.get_enable_wifi_connections())
        for bundle, app in APPS.items():
            async with await HouseArrestService.create(phone, bundle, documents_only=True) as service:
                assert service.service.mux_device.connection_type == 'Network'
                async for path, info in scan(service):
                    key = key_for(serial, bundle, path, info)
                    row = db.execute('SELECT filename, bytes, sha256 FROM imports WHERE source=?',(key,)).fetchone()
                    if not row:
                        raise ValueError(f'Not imported: {app}/{path}')
                    name, size, digest = row
                    original = db.execute('SELECT path FROM destinations WHERE source=?',(key,)).fetchone()
                    dest = Path(original[0]) if original else DEFAULT_ROOT / app / name
                    if not dest.exists() and str(dest) in trashed:
                        print('previously sent to Trash, skipped', app, name)
                        skipped += 1
                        continue
                    remote = await service.get_file_hash(path)
                    if (dest.stat().st_size != size or checksum(dest, 'sha1') != remote.hex()
                        or checksum(dest) != digest):
                        raise ValueError(f'Mismatch: {dest}')
                    print('verified',app, name, size, round(verify(dest), 2))
                    count += 1
                    total += size
    print('Network verified',count,total,'skipped',skipped)


if __name__ == '__main__':
    asyncio.run(audit())
