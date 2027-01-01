import json
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from hypothesis import given, strategies as st
import importer as imp
import prefetch as pf
import preview_store as store
from test_importer import Phone


class Ordering(unittest.TestCase):
    @given(st.lists(st.integers(1,10**8),min_size=1,max_size=25),st.integers(0,200))
    def test_focus_first_then_newest(self,times,focus):
        rows = [dict(id=str(i),time=t) for i,t in enumerate(times)]
        picked = str(focus%len(rows))
        actual = pf.order(rows,picked)
        self.assertEqual(actual[0]['id'],picked)
        self.assertEqual([r['time'] for r in actual[1:]],
                         sorted([r['time'] for r in rows if r['id']!=picked],reverse=True))
        self.assertEqual([r['time'] for r in pf.order(rows,'')],sorted(times,reverse=True))


class Prefetch(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)/'state'
        self.state.mkdir()
        self.enterContext(patch.object(imp,'STATE',self.state))
        self.enterContext(patch.object(imp,'CHUNK',64))
        self.enterContext(patch.object(imp,'RESERVE',0))
        self.worker = pf.Worker(self.state,os.getppid())
        self.phone = Phone(b'samplevideo'*128)
        self.phone.service = MagicMock()
        self.phone.service.mux_device.connection_type='Network'
        self.phone.fread = AsyncMock(wraps=self.phone.fread)
        self.bundle = list(imp.APPS)[1]
        self.row = self.clip(2)
        self.key = self.row['id']
        self.folder = self.worker.folder
        self.target = self.folder/(self.key+'.mov')
        self.part = self.folder/(self.key+'.part')
        self.write('clips.json',[self.row])
        self.write('last-check.json',{'connection':'Network'})
        self.worker.next_clip()

    def clip(self,n):
        path=f'/Documents/test {n}.MOV'
        return dict(id=imp.key_for('serial',self.bundle,path,self.phone.info),app=imp.APPS[self.bundle],
                    bundle=self.bundle,path=path,size=len(self.phone.data),time=n)

    def write(self,name,value):
        (self.state/name).write_text(json.dumps(value))

    async def copy(self):
        await self.worker.copy(self.phone,'serial',self.row)

    async def test_verified_once_relaunch_offline_and_import(self):
        await self.copy()
        self.assertEqual(self.target.read_bytes(),self.phone.data)
        self.assertFalse(self.part.exists())
        self.phone.fread.reset_mock()
        self.write('last-check.json',{'connection':'offline'})
        relaunched = pf.Worker(self.state,os.getppid())
        self.assertIsNone(relaunched.next_clip())
        self.assertEqual(relaunched.status[self.key]['phase'],'Ready')
        await self.copy()
        local = self.state/'import.part'
        with patch.object(imp,'verify',return_value=2.7):
            digest,duration = await imp.reuse_preview(self.phone,self.row['path'],self.phone.info,self.key,local)
        self.assertEqual(digest,imp.checksum(local))
        self.assertEqual(duration,2.7)
        self.phone.fread.assert_not_awaited()
        self.write('history.json',[{'id':self.key,'path':str(local)}])
        self.assertIsNone(relaunched.next_clip())
        self.assertFalse(self.target.exists())
        self.assertEqual(local.read_bytes(),self.phone.data)

    async def test_interrupt_resume_exact_offset(self):
        self.phone.break_at = 128
        with self.assertRaises(ConnectionError):
            await self.copy()
        self.assertEqual(self.part.stat().st_size,128)
        self.assertFalse(self.target.exists())
        self.phone.break_at = None
        self.phone.fseek = AsyncMock(wraps=self.phone.fseek)
        await self.copy()
        self.phone.fseek.assert_awaited_once_with(1,128)
        self.assertEqual(self.target.read_bytes(),self.phone.data)

    async def test_priority_preempts_and_pause_yields(self):
        other = self.clip(1)
        self.write('clips.json',[other,self.row])
        self.assertEqual(self.worker.next_clip(),self.row)
        self.write('preview-focus.json',dict(id=other['id'],pid=os.getppid()))
        with self.assertRaises(pf.YieldWork):
            await self.copy()
        self.assertEqual(self.worker.next_clip(),other)
        (self.state/('request-'+self.key)).touch()
        self.assertIsNone(self.worker.next_clip())
        self.assertEqual(self.worker.status[self.key]['phase'],'Paused')

    async def test_checksum_change_and_usb_fail_closed(self):
        self.phone.service.mux_device.connection_type='USB'
        with self.assertRaises(ConnectionError):
            await self.copy()
        self.phone.fread.assert_not_awaited()
        self.phone.service.mux_device.connection_type='Network'
        self.part.write_bytes(b'wrong bytes')
        with self.assertRaises(ValueError):
            await self.copy()
        self.assertFalse(self.target.exists() or self.part.exists())
        self.phone.info['st_mtime']+=timedelta(seconds=1)
        with self.assertRaises(ValueError):
            await self.copy()

    async def test_deletion_during_read_never_republishes(self):
        read = self.phone.fread
        async def remove(*args):
            data = await read(*args)
            self.write('clips.json',[])
            store.discard(self.state,self.key)
            return data
        self.phone.fread = remove
        with self.assertRaises(FileNotFoundError):
            await self.copy()
        self.assertFalse(self.target.exists() or self.part.exists())
        self.assertIsNone(self.worker.next_clip())

    async def test_previous_boot_and_stale_cleanup_only(self):
        await self.copy()
        old = self.folder.parent/('a'*36)
        old.mkdir()
        stale = old/(self.key+'.part')
        stale.write_bytes(b'prefix')
        keep = old/'personal.mov'
        keep.write_bytes(b'keep')
        store.sweep(self.state)
        self.assertFalse(stale.exists())
        self.assertTrue(self.target.exists())
        store.sweep(self.state,set())
        self.assertFalse(self.target.exists())
        self.assertEqual(keep.read_bytes(),b'keep')
        with self.assertRaises(ValueError):
            store.discard(self.state,'../personal')

    async def test_low_space_does_not_evict_or_download(self):
        with patch.object(imp,'RESERVE',10**18):
            self.assertIsNone(self.worker.next_clip())
        self.assertEqual(self.worker.status[self.key]['phase'],'Low space')
        self.phone.fread.assert_not_awaited()

    async def test_wifi_service_integration(self):
        (self.state.parent/'device.json').write_text('{"serial":"serial"}')
        session = MagicMock()
        phone = session.__aenter__.return_value
        phone.paired=True
        phone.service.mux_device.connection_type='Network'
        context=MagicMock()
        context.__aenter__.return_value=self.phone
        with patch.object(imp,'create_using_usbmux',AsyncMock(return_value=session)) as conn, \
                patch.object(imp.HouseArrestService,'create',AsyncMock(return_value=context)) as app:
            await self.worker.fetch(self.row)
            conn.assert_awaited_once_with(serial='serial',connection_type='Network',autopair=False)
            app.assert_awaited_once_with(phone,self.bundle,documents_only=True)
        self.assertEqual(self.target.read_bytes(),self.phone.data)

    async def test_worker_loops_through_catalog_once(self):
        import asyncio
        rows=[self.clip(1),self.row]
        self.write('clips.json',rows)
        calls=[]
        async def fetch(row):
            calls.append(row['id'])
            await self.worker.copy(self.phone,'serial',row)
        self.worker.fetch=fetch
        self.worker.alive=lambda: len(calls)<2 or not self.target.exists() or not (self.folder/(rows[0]['id']+'.mov')).exists()
        await asyncio.wait_for(pf.supervise(self.worker),timeout=3)
        self.assertEqual(calls,[self.key,rows[0]['id']])
        self.assertIsNone(self.worker.next_clip())
        self.assertTrue(all(s['phase']=='Ready' for s in self.worker.status.values()))

    async def test_worker_yields_and_retries(self):
        import asyncio
        self.worker.fetch=AsyncMock(side_effect=[pf.YieldWork(),ConnectionError()])
        self.worker.alive=lambda: self.worker.fetch.await_count<2
        await asyncio.wait_for(self.worker.run(),timeout=3)
        self.assertIsNone(self.worker.next_clip())
        self.assertEqual(self.worker.status[self.key]['phase'],'Retrying')

    async def test_invalid_source_and_corrupt_preview_import(self):
        with self.assertRaises(ValueError):
            await self.worker.fetch(dict(self.row,path='/Documents/../wrong.mov'))
        await self.copy()
        self.target.write_bytes(b'+'*len(self.phone.data))
        local=self.state/'import.part'
        self.assertIsNone(await imp.reuse_preview(self.phone,self.row['path'],self.phone.info,self.key,local))
        self.assertFalse(local.exists() or self.target.exists())

    async def test_no_replacement_of_existing_partial(self):
        await self.copy()
        local=self.state/'import.part'
        local.write_bytes(b'keep')
        self.assertIsNone(await imp.reuse_preview(self.phone,self.row['path'],self.phone.info,self.key,local))
        self.assertEqual(local.read_bytes(),b'keep')
        self.assertTrue(self.target.exists())
