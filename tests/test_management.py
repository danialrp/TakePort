"""Management contracts with private fixture directories and no device access."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from hypothesis import given, strategies as st

import management as m
import preview_store as store


class Planning(unittest.TestCase):
    @given(st.lists(st.integers(1,10**9),max_size=50),st.integers(1,10**10),st.integers(0,30))
    def test_limit_and_count(self, sizes, budget, count):
        rows = [dict(id=str(n),size=size,time=n) for n,size in enumerate(sizes)]
        plan = store.plan(rows,'','',count,budget)
        self.assertLessEqual(len(plan),count)
        self.assertLessEqual(sum(r['size'] for r in plan),budget)
        self.assertEqual(plan,sorted(plan,key=lambda r:-r['time']))
        self.assertEqual(store.plan(rows,'','',-1,0),rows[::-1])

    @given(st.text(max_size=36))
    def test_project_is_one_component(self, name):
        try:
            options = m.validate({'project':name})
        except ValueError:
            return
        self.assertEqual(Path(options['project']).parts,(name,))
        self.assertFalse(name.startswith('.'))

    def test_invalid_configuration(self):
        for config in ({'limit':-1},{'limit':True},{'version':2},{'count':-2},
                       {'folders':'/absolute'},{'folders':'../x'},{'folders':'x//y'},
                       {'folders':'{bad}'},{'filename':'{app}/{name}'},{'filename':'..'},
                       {'project':'.incoming'},{'reuse':'yes'},{'priority':'../clip'}):
            with self.subTest(config=config),self.assertRaises(ValueError):
                m.validate(config)

    def test_no_follow_and_collision_safety(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/'redirect').symlink_to(root)
            with self.assertRaises(ValueError):
                m.location(root,m.validate({'folders':'redirect/child'}),'App','take.mov',0,1)
            self.assertFalse((root/'child').exists())
            folder,name=m.location(root,m.validate({'folders':'{project}/{app}','project':'Project A',
                'filename':'{take} {name}'}),'Camera','test.MOV',0,1024)
            self.assertEqual(folder,root/'Project A/Camera')
            self.assertEqual(name,'1024 test.MOV')

    def test_lru_reserves_incoming_and_protects_active(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            files=[root/(str(i)*64+'.mov') for i in range(4)]
            for i,path in enumerate(files):
                path.write_bytes(b'1234')
                os.utime(path,(i+1,i+1))
            (root/'unrelated.mov').write_bytes(b'keep')
            (root/('a'*64+'.part')).symlink_to(files[-1])
            used=store.trim(root,12,{'0'*64},('b'*64,4))
            self.assertEqual(used,8)
            self.assertEqual([x.exists() for x in files],[True,False,False,True])
            self.assertEqual((root/'unrelated.mov').read_bytes(),b'keep')
            self.assertTrue((root/('a'*64+'.part')).is_symlink())

    def test_only_confirmed_destination_counts(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/'state').mkdir()
            phone=root/'device.json'
            phone.write_text(json.dumps({'serial':'fixture-a'}))
            ledger=m.Receipts(root)
            self.assertTrue(ledger.prepare({'id':'one'},'identical'))
            self.assertTrue(ledger.prepare({'id':'two'},'identical'))
            ledger.confirm('one')
            self.assertFalse(ledger.prepare({'id':'other'},'identical'))
            self.assertTrue(ledger.prepare({'id':'other','allowDuplicate':True},'identical'))
            self.assertTrue(ledger.prepare({'id':'changed'},'different'))
            phone.write_text(json.dumps({'serial':'fixture-b'}))
            self.assertTrue(ledger.prepare({'id':'three'},'identical'))
