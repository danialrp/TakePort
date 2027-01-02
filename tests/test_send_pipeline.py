"""Native Mac queue to Swift receiver, replacing only the phone and Photos transaction."""
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest


@unittest.skipUnless(shutil.which('swiftc') and shutil.which('ffmpeg'), 'Requires Swift and ffmpeg')
class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = root = Path(tmp.name) / 'Mac queue'
        (root / '.venv/bin').mkdir(parents=True)
        launcher = root / '.venv/bin/python'
        launcher.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n')
        launcher.chmod(0o700)
        (root / 'receiver').mkdir()
        (root / 'device.json').write_text('{"serial":"demo"}')
        (root / 'send_photos.py').write_text(
            f"import sys\nsys.path.insert(0,{str(Path.cwd())!r})\n"
            f"from phone_fixture import start, BASE\nassert str(BASE) == {str(root.resolve())!r}\nstart()\n")
        # Keep the fixture rooted in the isolated project even when the checkout is live.
        shutil.copy('tests/phone_fixture.py',root / 'phone_fixture.py')
        for output, sources in [('inbox',['ios/Inbox.swift','tests/InboxHarness.swift']),
                                ('queue',['SendPhotos.swift','tests/PipelineHarness.swift'])]:
            subprocess.run(['swiftc','-parse-as-library','-warnings-as-errors',*sources,'-o',root/output],check=True)
        for name in ('first image.png','second movie.mp4','last.JPG'):
            subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','testsrc=size=640x360:rate=12',
                            '-frames:v','24' if name.endswith('mp4') else '1', root / name],check=True)
        shutil.copy(root/'second movie.mp4',root/'lost-clip.mp4')

    def run_queue(self, names, expected):
        r = self.root
        (r/'publications').write_text('')
        (r/'state/send-queue.json').unlink(missing_ok=True)
        output = subprocess.check_output([r/'queue',r,*names],text=True,timeout=75)
        self.assertEqual(output.strip().splitlines(),expected)
        self.assertEqual((r/'publications').read_text().splitlines(),names)
        self.assertFalse([x for x in (r/'receiver').iterdir() if x.suffix in ('.ready','.part','.working')])

    def test_multi_input_to_native_receipts(self):
        self.run_queue(['first image.png','second movie.mp4','last.JPG'], ['saved,saved,saved'])

    def test_lost_reply_then_status_check(self):
        self.run_queue(['lost-clip.mp4','last.JPG'],['unknown,queued','saved,queued','saved,saved'])

    def test_long_video_and_non_ascii_names(self):
        movie = self.root / 'ویدیو 01 🎥.mov'
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','testsrc2=size=1280x720:rate=30',
                        '-frames:v','100','-c:v','rawvideo','-pix_fmt','uyvy422',movie],check=True)
        self.assertGreater(movie.stat().st_size, 160 * 1024**2)
        self.run_queue([movie.name, 'first image.png'], ['saved,saved'])
