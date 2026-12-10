import sqlite3,unittest
from unittest.mock import patch
from store import init,allowed
from payment_review import set_package,claim_checkout
from release_services import invoice,invoice_fresh,ticket,my_tickets,inbox,answer
class ReleaseServicesTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11","LIVE_PAYMENTS_ENABLED":"true"})
    def test_invoice_and_tickets(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,));db.execute("INSERT INTO episodes VALUES(?,1,'x','x.mp3')",(sid,));db.commit()
        set_package(db,10,sid,"monthly",30,50)
        calls=[]
        def api(method,**kw):
            calls.append((method,kw));return "https://t.me/$fixture"
        with self.assertRaises(ValueError):invoice(db,1,sid,"monthly",49,api)
        r=invoice(db,1,sid,"monthly",50,api)
        self.assertEqual(calls[0][1]["currency"],"XTR")
        self.assertEqual(calls[0][1]["payload"],r["order_id"])
        self.assertFalse(allowed(db,1,sid))
        self.assertTrue(invoice_fresh(db,r["order_id"]))
        self.assertTrue(claim_checkout(db,r["order_id"],"q"))
        with self.assertRaises(ValueError):invoice(db,1,sid,"monthly",50,api)
        ident=ticket(db,1,"audio","Episode not playing")
        self.assertEqual(my_tickets(db,2),[])
        self.assertEqual(inbox(db,10)["tickets"][0]["id"],ident)
        with self.assertRaises(ValueError):answer(db,2,ident,"reply")
        answer(db,10,ident,"Please reopen the app")
        self.assertEqual(my_tickets(db,1)[0]["state"],"answered")
        self.assertEqual(inbox(db,10)["tickets"],[])
