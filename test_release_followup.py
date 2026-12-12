import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from intake_ops import due_imports, failure, cancel, can_process
from store import connect, init
from studio_cast import pronounce, pronunciation, draft_captions
from telegram_auth import authenticate


class Recovery(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(root) / "db"
        self.db = self.enterContext(closing(connect(self.path)))
        init(self.db)
        with self.db:
            self.db.executemany("INSERT INTO telegram_inbox(chat,message) VALUES('-1001',?)",
                                [(n,) for n in range(1, 8)])
        self.rows = due_imports(self.db)

    @patch("intake_ops.time.time", return_value=100)
    def test_restart_fairness_budget_and_stale_worker(self, clock):
        for row in self.rows:
            failure(self.db, row, TimeoutError(), automatic=True)
        with closing(connect(self.path)) as db:
            init(db)
            self.assertEqual([r["message"] for r in due_imports(db)], [6, 7])
            row = self.rows[0]
            self.assertFalse(can_process(db, row, "unused"))
            failure(db, row, TimeoutError(), automatic=True)
            for now in (160, 460, 2260):
                clock.return_value = now
                self.assertEqual(due_imports(db)[0]["message"], 1)
                failure(db, row, TimeoutError(), automatic=True)
            self.assertEqual(db.execute("SELECT state FROM telegram_inbox WHERE message=1").fetchone()[0], "review")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM intake_retryable").fetchone()[0], 1)

    @patch.dict("os.environ", {"OWNER_TELEGRAM_ID":"10"})
    @patch("intake_ops.time.time", return_value=100)
    def test_rate_limit_cancel_and_ambiguous_copy(self, clock):
        for row, code in zip(self.rows, [429, 403]):
            failure(self.db, row, HTTPError("hidden", code, "hidden", {"Retry-After":"900"}, None), automatic=True)
        self.assertEqual(self.db.execute("SELECT due FROM intake_backoff").fetchone()[0], 1000)
        self.assertFalse(self.db.execute("SELECT 1 FROM intake_retryable").fetchone())
        cancel(self.db, 10, "-1001", 1)
        with self.db:
            self.db.execute("UPDATE telegram_inbox SET state='copying' WHERE message=3")
        failure(self.db, self.rows[2], TimeoutError(), automatic=True)
        self.assertFalse(self.db.execute("SELECT 1 FROM intake_backoff").fetchone())
        self.assertEqual(self.db.execute("SELECT state FROM telegram_inbox WHERE message=3").fetchone()[0], "copying")


class StudioAndAuth(unittest.TestCase):
    def test_tamil_whole_words(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"pronunciation.json"
            path.write_text(json.dumps({"கதை":"கதய்", "TSU":"டி எஸ் யூ"}))
            rules = pronunciation(Path(root)/"1")
            self.assertEqual(pronounce("கதை, கதைகள்! TSU", rules), "கதய், கதைகள்! டி எஸ் யூ")
            path.write_text('{"word": ""}')
            with self.assertRaises(ValueError):
                pronunciation(Path(root)/"1")

    def test_publish_gate(self):
        import studio
        with patch.dict("os.environ", {"STUDIO_PUBLISH_ENABLED":"false"}):
            with self.assertRaisesRegex(ValueError, "disabled"):
                studio.publish(None)
        with tempfile.TemporaryDirectory() as root, patch.dict("os.environ", {
                "STUDIO_PUBLISH_ENABLED":"true", "STUDIO_ASR_URL":"http://fixture"}):
            job = Path(root)
            (job/"job.json").write_text("{}")
            (job/"state.json").write_text('{"status":"review","qa":{"passed":false}}')
            with self.assertRaisesRegex(ValueError, "speech QA"):
                studio.publish(job)

    def test_caption_times(self):
        srt = draft_captions([("urgent","வா!"),("question","எங்கே?")], [1,3], 5)
        self.assertIn("00:00:01,250 --> 00:00:05,000\nஎங்கே?", srt)

    def test_malformed_auth(self):
        for query in ("hash="+"அ"*64, "a=b%0Ac=d&hash=x"):
            with self.assertRaises(ValueError):
                authenticate(query, "fixture")
