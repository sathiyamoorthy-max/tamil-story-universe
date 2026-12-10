import sqlite3,unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from store import init,allowed
from features import month_end
from playback_access import access_state,guarded_stream
class PlaybackExpiryTests(unittest.TestCase):
    def test_boundaries_and_other_grants(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid,other=[r[0] for r in db.execute("SELECT id FROM stories LIMIT 2")]
        db.execute("UPDATE stories SET licensed=1 WHERE id IN (?,?)",(sid,other))
        tz=ZoneInfo("Asia/Kolkata")
        start=int(datetime(2027,4,1,9,tzinfo=tz).timestamp())
        end=int(datetime(2027,5,1,0,tzinfo=tz).timestamp())
        self.assertEqual(month_end(start),end)
        db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(1,?,?,'month')",(sid,end))
        db.execute("INSERT INTO grants(user_id,story_id,charge) VALUES(1,?,'other')",(other,))
        self.assertEqual(access_state(db,1,sid,end-1)["expires_at"],end)
        self.assertFalse(access_state(db,1,sid,end)["allowed"])
        self.assertFalse(allowed(db,1,sid,end))
        self.assertTrue(access_state(db,1,other,end)["allowed"])
        self.assertFalse(access_state(db,2,other,end)["allowed"])
        db.execute("INSERT INTO grants(user_id,story_id,charge) VALUES(1,?,'life')",(sid,))
        self.assertIsNone(access_state(db,1,sid,end)["expires_at"])
        self.assertTrue(access_state(db,1,sid,end)["allowed"])
    def test_stream_stops_at_deadline(self):
        ticks=iter([99,100])
        self.assertEqual(list(guarded_stream(iter([b"a",b"b"]),lambda:True,100,lambda:next(ticks))),[b"a"])
    def test_stream_stops_after_revocation(self):
        times=iter([1,3]);checks=iter([True,False])
        self.assertEqual(list(guarded_stream(iter([b"a",b"b"]),lambda:next(checks),None,lambda:next(times))),[b"a"])
