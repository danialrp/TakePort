"""Execute the native review model and decoder with disposable local media."""
from pathlib import Path
import subprocess
import tempfile
import unittest


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        root = Path(temp.name)
        subprocess.run(["swiftc", "-parse-as-library", "-warnings-as-errors",
                        "Review.swift", "ReviewMedia.swift", "tests/ReviewHarness.swift",
                        "-o", root / "review"], check=True, timeout=100)
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=320x180:rate=24", "-t", "3", "-c:v",
                        "mpeg4", root / "clip.mp4"], check=True, timeout=30)
        cls.output = subprocess.check_output([root / "review", root], text=True, timeout=100)

    def test_persistence(self):
        self.assertIn("PASS reviews", self.output)

    def test_selection_properties(self):
        self.assertIn("PASS selection", self.output)

    def test_shortcuts(self):
        self.assertIn("PASS shortcuts", self.output)

    def test_import_safety_matrix(self):
        self.assertIn("PASS batch", self.output)

    def test_metadata(self):
        self.assertIn("PASS metadata", self.output)

    def test_real_frame_decoding(self):
        self.assertIn("PASS frames", self.output)
