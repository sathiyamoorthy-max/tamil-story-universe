import unittest,sqlite3
from unittest.mock import patch
from store import init
from chat_library import range_value,player_url,card,message
class ChatLibraryTests(unittest.TestCase):
    def test_range(self):
        self.assertEqual(range_value("61-101"),(61,101))
        self.assertEqual(range_value("505"),(505,505))
        for s in ("0","1-101","10-1","a","1000001"):
            with self.assertRaises(ValueError):range_value(s)
    def test_entitlement(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
        db.execute("INSERT INTO episodes VALUES(?,1,'test','test.mp3')",(sid,));db.commit()
        calls=[]
        def call(method,**kw):calls.append((method,kw))
        with patch.dict("os.environ",{"MINIAPP_URL":"https://example.com/","STORY_COVER_FILE_IDS_JSON":"{}"}):
            card(db,1,1,sid,call)
            self.assertIn("Access required",calls[-1][1]["text"])
            db.execute("INSERT INTO grants(user_id,story_id,charge) VALUES(1,?,'test')",(sid,));db.commit()
            card(db,1,1,sid,call)
            self.assertTrue(message(db,1,1,"1-10",call))
            self.assertIn("story="+sid,calls[-1][1]["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"])
            db.execute("UPDATE grants SET revoked=1");db.commit()
            message(db,1,1,"1",call)
            self.assertNotIn("reply_markup",calls[-1][1])
            self.assertIn("expired",calls[-1][1]["text"])
