import unittest,sqlite3,time
from unittest.mock import patch
from store import init
import native_menu as n
import chat_library as l
class NativeAuditTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","MINIAPP_URL":""})
    def test_account_and_stale_inputs(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        calls=[]
        def call(method,**kw):calls.append((method,kw))
        n.action(db,11,call,"account")
        self.assertIn("nav:orders",str(calls[-1]))
        self.assertIn("nav:alerts",str(calls[-1]))
        n.action(db,10,call,"support")
        self.assertIn("Support inbox",calls[-1][1]["text"])
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        n.prompt(db,10,call,"rename",sid)
        self.assertFalse(n.message(db,10,10,"",call))
        l.catalogue(db,10,10,call)
        self.assertIsNone(db.execute("SELECT 1 FROM native_menu_state WHERE user_id=10").fetchone())
        n.prompt(db,10,call,"rename",sid)
        db.execute("UPDATE native_menu_state SET expires=0");db.commit()
        self.assertTrue(n.message(db,10,10,"Not a rename",call))
        self.assertIn("expired",calls[-1][1]["text"])
        self.assertIsNone(db.execute("SELECT 1 FROM stories WHERE title='Not a rename'").fetchone())
        n.detail(db,10,call,sid)
        for key in ("e:source:","e:block:","e:visibility:","e:preview:"):
            self.assertIn(key,str(calls[-1]))
