import tempfile,unittest
from pathlib import Path
from studio_jobs import lock,reserve,artifact_hashes,matches
class JobTests(unittest.TestCase):
    def test_lease(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"lock"
            with lock(path) as first:
                self.assertTrue(first)
                with lock(path) as second:self.assertFalse(second)
            with lock(path) as third:self.assertTrue(third)
    def test_duplicate_and_artifacts(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            text=" ".join("word"+str(n) for n in range(50))
            self.assertTrue(reserve(root,"one",text)["passed"])
            self.assertTrue(reserve(root,"one",text)["passed"])
            self.assertFalse(reserve(root,"two",text)["passed"])
            (root/"script.txt").write_text(text);(root/"audio.mp3").write_bytes(b"audio")
            r={"artifacts":artifact_hashes(root)}
            self.assertTrue(matches(root,r))
            (root/"audio.mp3").write_bytes(b"changed")
            self.assertFalse(matches(root,r))
