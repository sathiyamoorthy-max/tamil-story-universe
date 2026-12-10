import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import studio
class StudioTests(unittest.TestCase):
    def test_chunks(self):
        words="தமிழ் கதை அழகான உலகம் "*60
        parts=studio.chunks(words,50)
        self.assertEqual(" ".join(parts), " ".join(words.split()))
        self.assertTrue(all(len(x)<=50 for x in parts))
    def test_queue(self):
        with tempfile.TemporaryDirectory() as d,patch.object(studio,"ROOT",Path(d)):
            job=studio.queue("Original title","Original world and characters, written by the operator.",1)
            self.assertTrue(job.parent.name.startswith("own-"))
            self.assertTrue((job/"job.json").exists())
            with self.assertRaises(FileExistsError): studio.queue("Original title","Original world and characters, written by the operator.",1)
