import unittest,sqlite3
from store import init,allowed,claim_daily
from rewards import balance,redeem,claim_promo,promo_digest

class RewardTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:");self.db.row_factory=sqlite3.Row;init(self.db)
        self.sid=self.db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        self.db.execute("UPDATE stories SET licensed=1 WHERE id=?",(self.sid,))
        self.db.execute("INSERT INTO episodes VALUES(?,1,'a','a.mp3')",(self.sid,))
        self.db.execute("INSERT INTO reward_offers VALUES(?,5,1,1)",(self.sid,))
        self.db.commit()
    def test_wallet(self):
        with self.assertRaises(ValueError): redeem(self.db,1,self.sid,100)
        claim_daily(self.db,1,"2026-12-10")
        self.assertEqual(redeem(self.db,1,self.sid,100),0)
        self.assertTrue(allowed(self.db,1,self.sid,101))
        self.assertFalse(allowed(self.db,2,self.sid,101))
        with self.assertRaises(ValueError): redeem(self.db,1,self.sid,101)
        self.assertEqual(claim_daily(self.db,1,"2026-12-10"),0)
    def test_promo(self):
        code="abcdefghijklmnopqrstuv"
        self.db.execute("INSERT INTO promo_codes VALUES(?,?,1,200,1,1)",(promo_digest(code),self.sid));self.db.commit()
        self.assertEqual(claim_promo(self.db,1,code,100),self.sid)
        with self.assertRaises(ValueError): claim_promo(self.db,2,code,101)
        with self.assertRaises(ValueError): claim_promo(self.db,1,code,101)
