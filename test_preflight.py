import unittest
from preflight import checks
from studio_mix import mix_music
class ReadinessTests(unittest.TestCase):
    def test_no_secret_leak(self):
        secret="unique-secret-value"*4
        r=checks({"APP_SECRET":secret,"TELEGRAM_BOT_TOKEN":secret,"MINIAPP_URL":"http://example.com"})
        self.assertTrue(r["web_secret"]);self.assertFalse(r["telegram_https_url"])
        self.assertNotIn(secret,str(r))
    def test_invalid_track(self):
        with self.assertRaises(ValueError): mix_music("a","b","/tmp/allowed","../../etc/passwd")
