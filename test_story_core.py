import unittest
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from story_core import Entitlement, can_listen, verify_episode

class RulesTest(unittest.TestCase):
    def test_story_isolation(self):
        grants = [Entitlement(1, "avatar", None)]
        self.assertTrue(can_listen(1, "avatar", grants, True))
        self.assertFalse(can_listen(1, "king", grants, True))
        self.assertFalse(can_listen(2, "avatar", grants, True))
        self.assertFalse(can_listen(1, "avatar", grants, False))

    def test_expiry_and_revocation(self):
        now = datetime.now(timezone.utc)
        self.assertFalse(can_listen(1, "king", [Entitlement(1, None, now-timedelta(seconds=1))], True, now))
        self.assertFalse(can_listen(1, "king", [Entitlement(1, None, None, True)], True, now))
        self.assertTrue(can_listen(1, "king", [Entitlement(1, None, now+timedelta(days=1))], True, now))

    def test_episode(self):
        args = dict(expected_story="king", source_story="king", expected_number=1,
                    source_number=1, audio=b"sample", trusted_digest=sha256(b"sample").hexdigest(), authorized=True)
        self.assertTrue(verify_episode(**args))
        for bad in [dict(source_story="avatar"), dict(source_number=2), dict(audio=b"wrong"), dict(authorized=False), dict(trusted_digest="")]:
            self.assertFalse(verify_episode(**(args | bad)))

if __name__ == "__main__":
    unittest.main()
