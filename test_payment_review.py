import sqlite3,unittest
from unittest.mock import patch
from store import init,allowed,refund
from payment_review import set_package,create,record,approve,refunded
class ReviewTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11,10"})
    def test_two_approvals(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
        db.execute("INSERT INTO episodes VALUES(?,1,'x','x.mp3')",(sid,));db.commit()
        set_package(db,10,sid,"lifetime",100,77)
        order,stars,days=create(db,1,sid,"lifetime")
        p={"currency":"XTR","invoice_payload":order,"total_amount":stars,"telegram_payment_charge_id":"receipt"}
        self.assertFalse(record(db,1,dict(p,total_amount=1)))
        self.assertTrue(record(db,1,p))
        self.assertFalse(allowed(db,1,sid))
        self.assertEqual(approve(db,11,order)[0],"pending")
        self.assertEqual(approve(db,11,order)[0],"pending")
        self.assertFalse(allowed(db,1,sid))
        self.assertEqual(approve(db,10,order)[0],"active")
        from release_services import inbox
        self.assertEqual(inbox(db,10)["sales"][0]["stars_after_refunds"],77)
        self.assertEqual(inbox(db,10)["expiring_scopes"],0)
        self.assertTrue(allowed(db,1,sid));self.assertFalse(allowed(db,2,sid))
        events=db.execute("SELECT actor,action FROM owner_audit WHERE scope=? ORDER BY id",(order,))
        self.assertEqual([tuple(r) for r in events],[(11,"payment_verified"),(10,"payment_activated")])
        refund(db,"receipt",1);refunded(db,"receipt",1)
        self.assertFalse(allowed(db,1,sid))
        self.assertEqual(inbox(db,10)["sales"][0]["stars_after_refunds"],0)
        with self.assertRaises(ValueError):approve(db,10,order)
