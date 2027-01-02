import pathlib
import subprocess
import sys
import tempfile
import unittest


class Dashboard(unittest.TestCase):
    def test_diagnostics_from_another_directory(self):
        with tempfile.TemporaryDirectory() as home:
            folder = pathlib.Path(home)
            binary = folder / 'harness'
            subprocess.run(['swiftc','-parse-as-library','-warnings-as-errors','SendPhotos.swift',
                            'Health.swift','tests/HealthHarness.swift','-o',binary],check=True)
            subprocess.run([binary,folder/'test project',sys.executable],cwd=folder,check=True,timeout=20)
