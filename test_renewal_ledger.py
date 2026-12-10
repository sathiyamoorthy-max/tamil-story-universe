import unittest,sqlite3
from unittest.mock import patch
from store import init,refund,allowed
from payment_review import set_package,create,record,approve
DAY=86400
class RenewalLedgerTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11"})
    def test_refund_dependency_chain(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid,other=[r[0] for r in db.execute("SELECT id FROM stories LIMIT 2")]
        for i,s in enumerate((sid,other)):
            db.execute("UPDATE stories SET licensed=1 WHERE id=?",(s,))
            db.execute("INSERT INTO episodes VALUES(?,1,?,?)",(s,str(i),str(i)+".mp3"))
        db.commit()
        for s in (sid,other):
            set_package(db,10,s,"monthly",30,50)
            set_package(db,10,s,"weekly",15,20)
        def buy(uid,s,plan,charge,at):
            order,stars,_=create(db,uid,s,plan)
            self.assertTrue(record(db,uid,{"currency":"XTR","invoice_payload":order,"total_amount":stars,"telegram_payment_charge_id":charge},at))
            approve(db,11,order,at);approve(db,10,order,at)
        def expiry(charge):
            return db.execute("SELECT expires FROM grants WHERE charge=?",(charge,)).fetchone()[0]
        t=100000
        buy(1,sid,"monthly","a",t)
        buy(1,sid,"weekly","b",t+DAY)
        buy(1,sid,"monthly","c",t+2*DAY)
        buy(1,other,"monthly","other",t)
        buy(2,sid,"monthly","different",t)
        self.assertEqual(expiry("c"),t+67*DAY)
        refund(db,"a",1)
        self.assertEqual(expiry("b"),t+8*DAY)
        self.assertEqual(expiry("c"),t+38*DAY)
        refund(db,"b",1)
        self.assertEqual(expiry("c"),t+32*DAY)
        refund(db,"b",1)
        self.assertEqual(expiry("c"),t+32*DAY)
        self.assertEqual(expiry("other"),t+30*DAY)
        self.assertEqual(expiry("different"),t+30*DAY)
        self.assertTrue(allowed(db,1,sid,t+31*DAY))
        self.assertFalse(allowed(db,1,sid,t+32*DAY))
        refund(db,"c",2)
        self.assertTrue(allowed(db,1,sid,t+3*DAY))
        refund(db,"c",1)
        self.assertFalse(allowed(db,1,sid,t+3*DAY))
        self.assertTrue(allowed(db,1,other,t+3*DAY))
