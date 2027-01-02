"""Local editing pipeline with synthetic media and the actual Swift worker launcher."""
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from fractions import Fraction
from urllib.parse import urlparse, unquote
from xml.etree import ElementTree as ET

from hypothesis import given, strategies as st

import edit_export as edit
import preview_store as store

KEY = 'a'*64
OTHER = 'b'*64


def video(path, fps='24', audio=True):
    cmd = ['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate='+fps]
    if audio:
        cmd += ['-f','lavfi','-i','sine=sample_rate=48000','-c:a','aac']
    subprocess.run(cmd+['-t','3','-c:v','mpeg4','-g','24',path],check=True,timeout=45)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Editing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        base = Path(temp.name)
        cls.harness = base/'harness'
        cls.movie = base/'video.mov'
        cls.silent = base/'silent.mp4'
        video(cls.movie)
        video(cls.silent,'30000/1001',False)
        subprocess.run(['swiftc','-warnings-as-errors','-parse-as-library','Review.swift',
                        'EditDesk.swift','tests/EditHarness.swift','-o',cls.harness],check=True,timeout=120)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.state = self.base/'state'
        self.state.mkdir()
        self.dest = self.base/'Destination & تست'
        self.dest.mkdir()
        (self.state/'destination.txt').write_text(str(self.dest))
        self.clip = self.base/'Demo & ثبت.mov'
        shutil.copyfile(self.movie,self.clip)
        self.saved = sha(self.clip)
        with sqlite3.connect(self.state/'history.sqlite') as db:
            db.execute('CREATE TABLE imports(source TEXT PRIMARY KEY,filename TEXT,bytes INTEGER,sha256 TEXT)')
            db.execute('CREATE TABLE destinations(source TEXT PRIMARY KEY,path TEXT)')
            db.execute('INSERT INTO imports VALUES(?,?,?,?)',(KEY,self.clip.name,self.clip.stat().st_size,self.saved))
            db.execute('INSERT INTO destinations VALUES(?,?)',(KEY,str(self.clip)))
        db.close()
        self.review(dict(markers=[500,1250],stars=4,favorite=True,rejected=False))
        self.events = []

    def review(self,review):
        (self.state/'clip-reviews.json').write_text(json.dumps(dict(version=1,grid=True,reviews={KEY:review})))

    def run_job(self,**opts):
        job = dict(ids=[KEY],title='Project',mode='project',proxies=True) | opts
        return edit.export(self.state,job,lambda **e:self.events.append(e))

    def preview(self):
        with store.locked(self.state) as cache:
            path = cache/(OTHER+'.mp4')
            shutil.copyfile(self.silent,path)
        (self.state/'clips.json').write_text(json.dumps([dict(id=OTHER,name='第二.mp4',
            path='/Documents/clip.mp4',size=path.stat().st_size)]))
        (self.state/'preview-cache.json').write_text(json.dumps(dict(boot=cache.name,
            entries={OTHER:dict(phase='Ready')})))
        return path

    def test_native_pipeline_and_upgrade(self):
        (self.base/'.venv/bin').mkdir(parents=True)
        (self.base/'.venv/bin/python').symlink_to(sys.executable)
        for file in ['edit_export.py','management.py','preview_store.py']:
            shutil.copyfile(file,self.base/file)
        out = subprocess.check_output([self.harness,self.base],text=True,timeout=90)
        self.assertIn('PASS native edits',out)
        root = ET.parse(self.dest/'Edits/Native/TakePort.fcpxml')
        marker = root.find('event/project/sequence/spine/asset-clip/marker')
        self.assertEqual((marker.get('value'),marker.get('start')),('Intro & beat','1/4s'))
        self.assertEqual(root.find('.//sequence').get('duration'),'1s')
        self.assertEqual(root.find('.//rating').get('value'),'favorite')
        self.assertEqual(root.find('.//keyword').get('value'),'TakePort 4 of 5')
        self.assertEqual(len(root.findall('event/asset-clip/marker')),1)
        self.assertEqual(sha(self.clip),self.saved)

    def test_mixed_selection_and_references(self):
        preview = self.preview()
        output = self.run_job(ids=[OTHER,KEY],title='A & B')
        root = ET.parse(output/'TakePort.fcpxml')
        self.assertEqual(root.find('event').get('name'),'A & B')
        assets = root.findall('resources/asset')
        self.assertEqual(len(assets),2)
        self.assertIsNone(assets[0].get('hasAudio'))
        self.assertEqual(assets[1].get('audioChannels'),'1')
        for asset,source in zip(assets,[preview,self.clip]):
            media,proxy = asset.findall('media-rep')
            self.assertEqual([media.get('kind'),proxy.get('kind')],['original-media','proxy-media'])
            paths = [Path(unquote(urlparse(e.get('src')).path)) for e in [media,proxy]]
            self.assertTrue(all(path.is_relative_to(output) for path in paths))
            self.assertEqual(sha(paths[0]),sha(source))
            decoded = edit.probe(paths[1])
            self.assertEqual((decoded['width'],decoded['height'],decoded['profile']),(160,90,'Proxy'))
            self.assertEqual(decoded['rate'],edit.probe(source)['rate'])
        timeline = root.findall('.//spine/asset-clip')
        self.assertEqual([a.get('ref') for a in timeline],[a.get('id') for a in assets])
        self.assertEqual(timeline[0].get('duration'),timeline[1].get('offset'))
        self.assertEqual(self.events[-1]['fraction'],1)
        self.assertTrue(preview.exists())

    def test_trim_from_cache_never_imports_full_source(self):
        src = self.preview()
        (self.state/'clip-reviews.json').write_text(json.dumps(dict(version=1,reviews={
            OTHER:dict(inMS=300,outMS=1300)})))
        out = self.run_job(ids=[OTHER],mode='trim',proxies=False)
        files = list((out/'Media').iterdir())
        self.assertEqual(len(files),1)
        self.assertEqual(edit.probe(files[0])['frames'],30)
        self.assertFalse((out/'Proxies').exists())
        self.assertTrue(src.exists())
        self.assertEqual(sha(src),sha(self.silent))
        with sqlite3.connect(self.state/'history.sqlite') as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM imports').fetchone()[0],1)
        db.close()

    def test_frame_accurate_audio_and_bounds(self):
        self.review(dict(inMS=500,outMS=1500,markers=[450,500,1300,1500],rejected=True))
        out = self.run_job()
        video_file, = (out/'Media').iterdir()
        info = edit.probe(video_file)
        self.assertEqual((info['frames'],info['channels'],info['profile']),(24,[1],'Standard'))
        root = ET.parse(out/'TakePort.fcpxml')
        self.assertEqual(root.find('.//rating').get('value'),'reject')
        self.assertEqual(len(root.findall('.//spine/asset-clip/marker')),2)
        self.assertEqual(root.find('.//spine/asset-clip/marker').get('start'),'0s')
        self.assertFalse(list(out.rglob('*.mp4')))

    def test_no_overwrites_or_partial_publication(self):
        out = self.run_job(proxies=False)
        self.assertFalse((out/'Proxies').exists())
        self.assertNotEqual(out,self.run_job(proxies=False))
        with self.assertRaises(edit.Issue):
            self.run_job(ids=[KEY,OTHER],proxies=False)
        self.assertEqual(len(list(out.parent.iterdir())),2)
        self.assertEqual(sha(self.clip),self.saved)

    def test_reject_stale_corrupt_and_linked_sources(self):
        self.clip.write_bytes(self.clip.read_bytes()[:-2]+b'XX')
        with self.assertRaises(edit.Issue):
            self.run_job()
        self.clip.unlink()
        self.clip.symlink_to(self.movie)
        with self.assertRaises(edit.Issue):
            self.run_job()
        self.preview()
        (self.state/'preview-cache.json').write_text('{}')
        with self.assertRaises(edit.Issue):
            self.run_job(ids=[OTHER])
        self.assertFalse(list((self.dest/'Edits').iterdir()))

    def test_invalid_names_jobs_and_ranges(self):
        for opts in (dict(ids=[]),dict(ids=['../bad']),dict(ids=[KEY,KEY]),dict(mode='other'),
                     dict(mode='trim'),dict(proxies=1)):
            with self.assertRaises(edit.Issue):
                self.run_job(**opts)
        for name in ['../bad','/tmp','a:b','.hidden','', 'a'*160]:
            with self.assertRaises((ValueError,edit.Issue)):
                self.run_job(title=name)
        for a,b in [(100,50),(-1,15),(200,30000),(12,13)]:
            self.review(dict(inMS=a,outMS=b))
            with self.assertRaises(edit.Issue):
                self.run_job()

    def test_disk_reserve_cancel_and_verified_source(self):
        with patch.object(edit,'RESERVE',10**18),self.assertRaises(edit.Issue):
            self.run_job()
        with patch.object(edit,'encode',side_effect=edit.Issue('cancelled')),self.assertRaises(edit.Issue):
            self.run_job()
        self.assertFalse(list((self.dest/'Edits').iterdir()))
        self.assertEqual(sha(self.clip),self.saved)

    def test_linked_destination_is_refused(self):
        (self.dest/'Edits').symlink_to(self.base)
        with self.assertRaises(edit.Issue):
            self.run_job()

    def test_exclusive_publication(self):
        target = self.base/'existing'
        target.mkdir()
        incoming = self.base/'staged'
        incoming.mkdir()
        with self.assertRaises(edit.Issue):
            edit.publish(incoming,target)
        self.assertTrue(target.is_dir() and incoming.is_dir())

    def test_source_timecode_is_preserved_in_proxy(self):
        timed = self.base/'timed.mov'
        subprocess.run(['ffmpeg','-v','error','-i',self.silent,'-c','copy','-timecode','01:00:00;00',timed],check=True)
        info = edit.probe(timed)
        self.assertEqual(info['start'],107892)
        proxy = edit.encode(timed,self.base/'proxy.mov',info,0,90,True,lambda _:None)
        self.assertEqual(proxy['start'],info['start'])

    def test_variable_rate_trim_at_nonzero_offset(self):
        src = self.base/'variable.mov'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',
                        'testsrc2=size=480x270:rate=30000/1001:duration=2',
                        '-vf',"select='not(eq(mod(n,7),2))'",'-fps_mode','vfr',
                        '-c:v','mpeg4',src],check=True)
        info = edit.probe(src)
        end = edit.bounds(info,{})[1]
        self.assertEqual(end,51)
        for start in [0,7,14,23]:
            result=edit.encode(src,self.base/f'{start}.mov',info,start,end,False,lambda _:None)
            self.assertEqual(result['frames'],end-start)
            self.assertEqual(result['rate'],info['rate'])

    def test_markers_at_trim_edges(self):
        self.review(dict(inMS=500,outMS=1500,markers=[499,500,1499,1500],
                         labels={'499':'before','500':'first','1499':'last','1500':'after'}))
        root=ET.parse(self.run_job(proxies=False)/'TakePort.fcpxml')
        for path in ['event/asset-clip/marker','.//spine/asset-clip/marker']:
            self.assertEqual([(node.get('value'),node.get('start')) for node in root.findall(path)],
                             [('first','0s'),('last','23/24s')])

    def test_portrait_rotation(self):
        portrait=self.base/'portrait.mov'
        subprocess.run(['ffmpeg','-v','error','-display_rotation:v:0','90','-i',self.movie,'-c','copy',portrait],check=True)
        info=edit.probe(portrait)
        self.assertEqual((info['width'],info['height']),(180,320))
        result=edit.encode(portrait,self.base/'proxy.mov',info,0,24,True,lambda _:None)
        self.assertEqual((result['width'],result['height']),(90,160))


class TimeMath(unittest.TestCase):
    @given(st.integers(0,2000),st.integers(1,500),st.sampled_from([Fraction(24),Fraction(25),
           Fraction(24000,1001),Fraction(30000,1001),Fraction(60),Fraction(120)]))
    def test_frame_times_round_trip(self,first,count,rate):
        start,end = [round(x*1000/rate) for x in [first,first+count]]
        info = dict(rate=rate,duration=Fraction(300))
        self.assertEqual(edit.bounds(info,dict(inMS=start,outMS=end)),(first,first+count))
        self.assertEqual(Fraction(edit.seconds(count,rate)[:-1])*rate,count)

    @given(st.integers(0,2000),st.sampled_from([24,25,30,50,60,120]))
    def test_marker_membership_before_frame_rounding(self,point,fps):
        rate=Fraction(fps)
        info=dict(rate=rate,width=320,height=180,duration=Fraction(1),start=0,channels=[],color=None)
        review=dict(inMS=500,outMS=1500,markers=[point])
        row=dict(name='Clip',info=info,review=review,media=Path('/fixture.mov'),
                 first=round(rate/2),end=round(3*rate/2),rate=rate)
        root=ET.fromstring(edit.document('Project',[row]))
        markers=root.findall('.//marker')
        self.assertEqual(len(markers),2 if 500<=point<1500 else 0)
        for marker in markers:
            position=Fraction(marker.get('start')[:-1])
            self.assertTrue(0<=position<1)
            self.assertEqual((position*rate).denominator,1)

    def test_drop_frame_timecode(self):
        self.assertEqual(edit.timecode('01:00:00;00',Fraction(30000,1001)),107892)
        self.assertEqual(edit.timecode('01:00:00:00',Fraction(24)),86400)
