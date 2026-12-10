import sqlite3,unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from features import month_end,recommendations,support_answer
from store import init,settle,allowed

class FeatureTests(unittest.TestCase):
    def test_calendar(self):
        zone=ZoneInfo("Asia/Kolkata")
        now=int(datetime(2026,12,10,19,0,tzinfo=zone).timestamp())
        end=int(datetime(2027,1,1,tzinfo=zone).timestamp())
        self.assertEqual(month_end(now),end)
        with sqlite3.connect(":memory:") as db:
            db.row_factory=sqlite3.Row;init(db)
            sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
            db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
            db.execute("INSERT INTO orders VALUES('calendar',1,?,10,-1,0)",(sid,))
            db.commit()
            self.assertTrue(settle(db,"calendar",1,10,"charge",now))
            self.assertTrue(allowed(db,1,sid,end-1))
            self.assertFalse(allowed(db,1,sid,end))
            self.assertEqual(recommendations(db,1),[])
    def test_faq(self):
        self.assertIn("OTP",support_answer("payment"))
