import unittest,sqlite3
from email_auth import init_email,start,finish
class EmailTests(unittest.TestCase):
    def test_flow(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init_email(db)
        key="s"*40
        ident,code=start(db,"test@example.com","link",key,1,now=100)
        self.assertIsNone(finish(db,ident,code,"link",key,2,101))
        self.assertEqual(finish(db,ident,code,"link",key,1,101),1)
        self.assertIsNone(finish(db,ident,code,"link",key,1,102))
        ident,code=start(db,"test@example.com","login",key,now=200)
        self.assertIsNone(finish(db,ident,code,"link",key,1,201))
        self.assertEqual(finish(db,ident,code,"login",key,now=201),1)
        self.assertIsNone(finish(db,ident,code,"login",key,now=202))
        self.assertEqual(start(db,"unknown@example.com","login",key,now=200),(None,None))
    def test_expiry(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init_email(db)
        key="s"*40
        ident,code=start(db,"a@example.com","link",key,1,now=100)
        self.assertIsNone(finish(db,ident,code,"link",key,1,700))
