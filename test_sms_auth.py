import sqlite3,unittest
from sms_auth import init_sms,begin,finish
class SMSTests(unittest.TestCase):
    def test_link_login(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init_sms(db)
        send=lambda p,d:{"status":"pending"}
        approved=lambda p,d:{"status":"approved"}
        ident=begin(db,"+919876543210","link",1,100,send)
        self.assertIsNone(finish(db,ident,"123456","link",2,101,approved))
        self.assertEqual(finish(db,ident,"123456","link",1,101,approved),1)
        self.assertIsNone(finish(db,ident,"123456","link",1,102,approved))
        ident=begin(db,"+919876543210","login",now=200,send=send)
        self.assertEqual(finish(db,ident,"123456","login",now=201,check=approved),1)
        self.assertIsNone(begin(db,"+919876543211","login",now=202,send=send))
