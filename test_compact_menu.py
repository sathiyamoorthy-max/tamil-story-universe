import unittest,sqlite3
from unittest.mock import patch
from store import init
import native_menu as n
import chat_library as l
class CompactMenuTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","MINIAPP_URL":"","LIVE_PAYMENTS_ENABLED":"false"})
    def test_pages_and_buttons(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        calls=[]
        def call(method,**data):calls.append((method,data))
        n.home(db,10,call)
        self.assertEqual(len(calls[-2][1]["reply_markup"]["keyboard"]),3)
        n.series(db,10,call)
        rows=calls[-1][1]["reply_markup"]["inline_keyboard"]
        self.assertLessEqual(sum(x["callback_data"].startswith("nav:s:") for r in rows for x in r),6)
        self.assertIn("Next",str(rows))
        def cb(uid,code):
            return n.callback(db,{"id":"q","from":{"id":uid},"message":{"message_id":42,"text":"Previous","chat":{"id":uid,"type":"private"}},"data":"nav:"+code},call)
        cb(10,"series:1")
        self.assertEqual(calls[-1][0],"editMessageText")
        self.assertIn("Page 2/",calls[-1][1]["text"])
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        cb(10,"e:sales:"+sid)
        off=calls[-1][1]["reply_markup"]["inline_keyboard"][0][1]["callback_data"][4:]
        cb(10,"e:playback:"+sid)
        cb(10,off)
        from owner_controls import row
        self.assertTrue(row(db,sid)["sales"])
        self.assertTrue(row(db,sid)["playback"])
        cb(10,"e:sales:"+sid)
        off=calls[-1][1]["reply_markup"]["inline_keyboard"][0][1]["callback_data"][4:]
        cb(10,off)
        from owner_controls import row
        self.assertFalse(row(db,sid)["sales"])
        cb(11,off)
        self.assertFalse(row(db,sid)["sales"])
        cb(10,"reports")
        self.assertIn("Active grant holders",calls[-1][1]["text"])
        cb(10,"osearch")
        n.message(db,10,10,"AVATAR",call)
        self.assertIn("Search: AVATAR",calls[-1][1]["text"])
        l.catalogue(db,11,11,call)
        self.assertNotIn("nav:s:",str(calls[-1][1]))
        self.assertIn("nav:home",str(calls[-1][1]))
