import unittest,sqlite3
from store import init,settle,refund
from rewards import balance
from referral_credit import credit
class ReferralCreditTests(unittest.TestCase):
    def test_credit_once_and_refund(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO referrals VALUES(2,1)")
        db.execute("INSERT INTO orders VALUES('order',2,?,10,0,0)",(sid,));db.commit()
        self.assertTrue(settle(db,"order",2,10,"charge",100))
        self.assertEqual(credit(db,2,"charge",20,101),1)
        self.assertEqual(balance(db,1),20)
        with self.assertRaises(ValueError): credit(db,2,"charge",20,102)
        refund(db,"charge",2)
        self.assertEqual(balance(db,1),0)
