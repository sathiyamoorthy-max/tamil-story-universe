import unittest,sqlite3
from store import init
class RoadmapTests(unittest.TestCase):
    def test_schema(self):
        with sqlite3.connect(":memory:") as db:
            init(db)
            for table in ("favourites","progress","requests","expected_episodes","audio_fingerprints","login_sessions"):
                self.assertIsNotNone(db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone())
            self.assertGreaterEqual(db.execute("SELECT COUNT(*) FROM stories").fetchone()[0],100)
