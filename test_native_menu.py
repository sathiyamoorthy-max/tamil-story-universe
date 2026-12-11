import sqlite3,unittest
from unittest.mock import patch
from store import init
import native_menu
class NativeMenuTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","MINIAPP_URL":""})
    def test_owner_and_customer(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        calls=[]
        def call(method,**data):calls.append((method,data))
        self.assertTrue(native_menu.message(db,10,10,"/start",call))
        self.assertIn("keyboard",calls[-2][1]["reply_markup"])
        self.assertIn("OWNER CONTROL CENTRE",calls[-1][1]["text"])
        native_menu.message(db,10,10,"➕ New Series",call)
        native_menu.message(db,10,10,"Menu fixture | original | own script",call)
        row=db.execute("SELECT id,licensed FROM stories WHERE title='Menu fixture'").fetchone()
        self.assertEqual(row["licensed"],0)
        sid=row["id"]
        def cb(uid,code):
            return native_menu.callback(db,{"id":"1","from":{"id":uid},"message":{"chat":{"id":uid,"type":"private"}},"data":"nav:"+code},call)
        cb(11,"e:rename:"+sid)
        self.assertEqual(calls[-1][1]["text"],"Owner only")
        cb(10,"e:rename:"+sid)
        native_menu.message(db,10,10,"Renamed fixture",call)
        self.assertEqual(db.execute("SELECT title FROM stories WHERE id=?",(sid,)).fetchone()[0],"Renamed fixture")
        native_menu.message(db,11,11,"/start",call)
        self.assertNotIn("Owner Panel",str(calls[-2][1]))
        self.assertTrue(calls[-2][1]["protect_content"])
        native_menu.register_commands(call)
        self.assertEqual(calls[-1][1]["scope"]["chat_id"],10)
