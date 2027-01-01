from unittest import TestCase
from tempfile import TemporaryDirectory
from pathlib import Path
import asyncio
import hashlib
from hypothesis import given, settings, strategies as st
from preview import bounds
import importer as imp
from test_importer import Phone
from unittest.mock import patch

class Properties(TestCase):
    @given(st.integers(1,10**12), st.integers(0,10**12), st.integers(0,10**12))
    @settings(max_examples=400)
    def test_ranges(self, size, start, end):
        value=f'bytes={start}-{end}'
        if start> end or start>=size:
            with self.assertRaises(ValueError): bounds(value,size)
        else:
            self.assertEqual(bounds(value,size),(start,min(end,size-1)))
        if start:
            self.assertEqual(bounds(f'bytes=-{start}',size),(max(0,size-start),size-1))
        if start<size:
            self.assertEqual(bounds(f'bytes={start}-',size),(start,size-1))

    @given(st.text(max_size=80))
    @settings(max_examples=300)
    def test_names(self, name):
        if imp.valid(name):
            self.assertEqual(Path(name).parts,(name,))
            self.assertFalse(name.startswith('.'))
            self.assertNotIn(chr(0),name)

    @given(st.binary(min_size=1,max_size=8192),st.integers(0,100000),st.integers(32,2048))
    @settings(max_examples=100, deadline=None)
    def test_random_interruption(self,data,pos,chunk):
        with TemporaryDirectory() as d,patch.object(imp,'STATE',Path(d)),patch.object(imp,'CHUNK',chunk),patch.object(imp,'RESERVE',0),patch.object(imp,'verify',return_value=1):
            p=Path(d)/'partial'
            p.write_bytes(data[:pos%(len(data)+1)])
            phone=Phone(data)
            digest,_=asyncio.run(imp.download(phone,'clip.mov',phone.info,p))
            self.assertEqual(p.read_bytes(),data)
            self.assertEqual(digest,hashlib.sha256(data).hexdigest())

    @given(st.binary(min_size=1,max_size=1024),st.binary(min_size=1,max_size=1024))
    @settings(max_examples=80, deadline=None)
    def test_publish_preserves_existing(self,first,second):
        with TemporaryDirectory() as d:
            folder=Path(d)
            original=folder/'sample.mov'
            original.write_bytes(first)
            p=folder/'new.part'
            p.write_bytes(second)
            digest=imp.checksum(p)
            output=imp.publish(p,folder,original.name,digest)
            self.assertEqual(output.read_bytes(),second)
            self.assertEqual(original.read_bytes(),first)
            self.assertEqual(output,imp.publish(p,folder,original.name,digest))
            self.assertEqual(output==original,first==second)
