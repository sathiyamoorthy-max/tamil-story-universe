import unittest,tempfile,os
from pathlib import Path
from unittest.mock import patch
import bot_heartbeat as b
class HeartbeatTests(unittest.TestCase):
    def test_freshness_and_reset(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{"BOT_HEARTBEAT_PATH":str(Path(d)/"pulse.json")}):
            self.assertFalse(b.healthy(100))
            b.mark(100)
            self.assertTrue(b.healthy(101))
            self.assertFalse(b.healthy(281))
            self.assertFalse(b.healthy(99))
            b.reset()
            self.assertFalse(b.healthy(102))
