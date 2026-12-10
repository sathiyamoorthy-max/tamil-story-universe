import unittest,sqlite3
from store import init,allowed,refund
from recurring import create,precheckout,receipt,cancel,PERIOD
class RecurringTests(unittest.TestCase):
    def test_two_cycles_cancel_and_refund(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
        db.execute("INSERT INTO episodes VALUES(?,1,'a','a.mp3')",(sid,));db.commit()
        ident=create(db,1,20,100)
        with self.assertRaises(ValueError):create(db,1,20,101)
        q={"id":"q","invoice_payload":ident,"from":{"id":2},"total_amount":20,"currency":"XTR"}
        self.assertFalse(precheckout(db,q,True,101))
        q["from"]["id"]=1
        self.assertTrue(precheckout(db,q,True,101))
        self.assertFalse(precheckout(db,dict(q,id="q2"),True,102))
        p={"currency":"XTR","invoice_payload":ident,"total_amount":20,"is_recurring":True,"is_first_recurring":True,"telegram_payment_charge_id":"first","subscription_expiration_date":102+PERIOD}
        self.assertTrue(receipt(db,1,p,102));self.assertTrue(receipt(db,1,p,102))
        self.assertFalse(receipt(db,2,p,102))
        self.assertTrue(allowed(db,1,sid,103))
        p2=dict(p,is_first_recurring=False,telegram_payment_charge_id="second",subscription_expiration_date=102+2*PERIOD)
        self.assertTrue(receipt(db,1,p2,102+PERIOD))
        calls=[]
        def api(method,**args):calls.append((method,args));return True
        self.assertTrue(cancel(db,1,api));self.assertEqual(calls[0][1]["telegram_payment_charge_id"],"first")
        self.assertTrue(allowed(db,1,sid,103+PERIOD))
        refund(db,"second",1)
        self.assertFalse(allowed(db,1,sid,103+PERIOD))
