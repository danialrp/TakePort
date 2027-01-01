import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Deployment(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name).resolve()
        self.base = self.home / 'different path' / 'TakePort'
        self.base.mkdir(parents=True)
        shutil.copy(ROOT/'install_agent.py', self.base)
        self.env = dict(os.environ, HOME=str(self.home))

    def test_render_is_relocatable_and_does_not_install(self):
        subprocess.run([sys.executable, self.base/'install_agent.py', '--render'],
                       cwd=self.home, env=self.env, check=True, capture_output=True)
        file = self.base/'dist/com.danial.iphone-import.plist'
        data = plistlib.loads(file.read_bytes())
        self.assertEqual(data['WorkingDirectory'], str(self.base))
        self.assertEqual(data['ProgramArguments'], [str(self.base/'.venv/bin/python'),str(self.base/'importer.py')])
        self.assertEqual(data['StandardErrorPath'], str(self.base/'state/agent-error.log'))
        self.assertEqual(data['StartInterval'], 20)
        self.assertTrue(data['RunAtLoad'])
        self.assertEqual(data['Umask'], 0o077)
        self.assertFalse((self.home/'Library/LaunchAgents').exists())
        self.assertFalse((self.base/'state').exists())

    def test_example_profile_cannot_load_a_job(self):
        (self.base/'.venv/bin').mkdir(parents=True)
        (self.base/'.venv/bin/python').touch()
        (self.base/'importer.py').touch()
        shutil.copy(ROOT/'device.example.json',self.base/'device.json')
        # No launchctl in this isolated PATH even if validation regresses.
        proc = subprocess.run([sys.executable,self.base/'install_agent.py'],cwd=self.home,
                              env=dict(self.env,PATH=str(self.base)),capture_output=True,text=True)
        self.assertNotEqual(proc.returncode,0)
        self.assertIn('Configure the paired device',proc.stderr)
        self.assertFalse((self.home/'Library/LaunchAgents').exists())
