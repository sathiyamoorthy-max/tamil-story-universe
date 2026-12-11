import sqlite3,unittest
from unittest.mock import patch
from store import init
from chat_protection import owner_chat,protect_for,outgoing
from chat_library import message
from owner_controls import command

class OwnerChatProtectionTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","ADMIN_TELEGRAM_ID":"11","PAYMENT_ADMIN_IDS":"11","MINIAPP_URL":""})
    def test_owner_only(self):
        self.assertTrue(owner_chat(10))
        self.assertTrue(owner_chat("10"))
        for chat in (11,12,-10010,"@owner",True,None):
            self.assertTrue(protect_for(chat))
        self.assertFalse(outgoing("sendMessage",{"chat_id":10,"protect_content":True})["protect_content"])
        self.assertTrue(outgoing("sendPhoto",{"chat_id":11,"protect_content":True})["protect_content"])
        self.assertTrue(outgoing("copyMessage",{"chat_id":10,"protect_content":True})["protect_content"])
        self.assertTrue(outgoing("sendAudio",{"chat_id":10,"protect_content":True})["protect_content"])
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        calls=[]
        def call(method,**data):calls.append(data)
        message(db,10,10,"/start",call)
        self.assertFalse(calls[-1]["protect_content"])
        message(db,12,12,"/start",call)
        self.assertTrue(calls[-1]["protect_content"])
        command(db,10,"/owner",call)
        self.assertFalse(calls[-1]["protect_content"])
        command(db,12,"/owner",call)
        self.assertTrue(calls[-1]["protect_content"])
        self.assertEqual(calls[-1]["text"],"Owner only")
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"invalid","ADMIN_TELEGRAM_ID":"11"})
    def test_invalid_owner_fails_closed(self):
        self.assertFalse(owner_chat(11))
