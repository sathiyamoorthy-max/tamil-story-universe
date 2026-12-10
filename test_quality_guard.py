import unittest,tempfile
from pathlib import Path
from genres import classify
from studio_guard import render_identity,check_render_identity
class QualityGuardTests(unittest.TestCase):
    def test_genre(self):
        self.assertEqual(classify("A fantasy adventure about magic and a dragon in a kingdom."),"Fantasy")
        self.assertIsNone(classify("A story about a young person."))
    def test_render(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            a=render_identity("first",{"speed":"1.3"})
            check_render_identity(p,a)
            check_render_identity(p,a)
            with self.assertRaises(ValueError): check_render_identity(p,render_identity("changed",{"speed":"1.3"}))
    def test_legacy_audio(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"part-0000.wav").write_bytes(b"old")
            with self.assertRaises(ValueError): check_render_identity(p,"new")
