import os,sqlite3,unittest
from unittest.mock import patch
from store import init
import chat_library,owner_controls
from miniapp_mode import miniapp_url
class ChatOnlyTests(unittest.TestCase):
    @patch.dict(os.environ,{"MINIAPP_URL":"","OWNER_TELEGRAM_ID":"10"})
    def test_no_webapp_buttons(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        calls=[]
        def call(method,**data):calls.append((method,data))
        self.assertIsNone(miniapp_url())
        self.assertTrue(chat_library.message(db,1,1,"/start",call))
        self.assertNotIn("web_app",str(calls))
        self.assertTrue(owner_controls.command(db,10,"/owner",call))
        self.assertIn("/manage",calls[-1][1]["text"])
        self.assertNotIn("web_app",str(calls))
    @patch.dict(os.environ,{"MINIAPP_URL":"https://example.com"})
    def test_https(self):
        self.assertEqual(miniapp_url(),"https://example.com")
