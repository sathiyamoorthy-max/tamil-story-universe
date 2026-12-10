import unittest,sqlite3
from unittest.mock import patch
from store import init
from payment_review import set_package,create,record,approve,claim_checkout,hold
from order_status import customer_orders,exceptions
class OrderStatusTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11"})
    def test_isolation_and_states(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,));db.execute("INSERT INTO episodes VALUES(?,1,'x','x.mp3')",(sid,));db.commit()
        set_package(db,10,sid,"weekly",10,20)
        order,stars,_=create(db,1,sid,"weekly")
        self.assertEqual(customer_orders(db,1),[])
        claim_checkout(db,order,"query")
        self.assertEqual(customer_orders(db,1)[0]["state"],"payment_unconfirmed")
        self.assertEqual(exceptions(db,10)[0]["order_id"],order)
        with self.assertRaises(ValueError):exceptions(db,1)
        record(db,1,{"currency":"XTR","invoice_payload":order,"total_amount":stars,"telegram_payment_charge_id":"private-receipt"},100)
        self.assertEqual(customer_orders(db,1)[0]["state"],"awaiting_admin")
        approve(db,11,order,100)
        self.assertEqual(customer_orders(db,1)[0]["state"],"awaiting_owner")
        approve(db,10,order,100)
        self.assertEqual(customer_orders(db,1,100)[0]["state"],"active")
        self.assertEqual(customer_orders(db,1,100+7*86400)[0]["state"],"expired_or_unavailable")
        self.assertNotIn("private-receipt",str(customer_orders(db,1,100)))
        self.assertEqual(customer_orders(db,2),[])
        self.assertEqual(exceptions(db,10),[])
