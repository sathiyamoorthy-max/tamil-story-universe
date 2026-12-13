import unittest,sqlite3
from unittest.mock import patch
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

    @patch.dict("os.environ",OWNER_TELEGRAM_ID="10",TRIALS_ENABLED="true",PROMOS_ENABLED="true")
    def test_trial_gift_and_customer_gates(self):
        from rewards import manage_promotion,claim_trial
        from customer_experience import catalogue
        from owner_controls import block
        from website import metrics
        db,sid=self.db,self.sid
        def entry():
            return next(r for r in catalogue(db,1,False) if r["id"]==sid)
        offer=dict(operation="trial",days=2,story=sid)
        with self.assertRaises(ValueError):manage_promotion(db,11,offer)
        with self.assertRaises(ValueError):manage_promotion(db,10,dict(offer,days=8))
        manage_promotion(db,10,offer)
        self.assertEqual(entry()["trial_days"],2)
        block(db,10,sid,1,True,"suspended")
        with self.assertRaises(ValueError):claim_trial(db,1,sid)
        block(db,10,sid,1,False,"restored")
        claim_trial(db,1,sid)
        self.assertTrue(entry()["unlocked"])
        self.assertIsNotNone(entry()["expires_at"])
        with db:db.execute("UPDATE grants SET expires=0")
        self.assertIsNone(entry()["trial_days"])
        with self.assertRaises(ValueError):claim_trial(db,1,sid)
        gift=manage_promotion(db,10,dict(offer,operation="gift"))
        manage_promotion(db,10,dict(operation="cancel_gift",id=gift["id"]))
        with self.assertRaises(ValueError):claim_promo(db,1,gift["code"])
        gift=manage_promotion(db,10,dict(offer,operation="gift"))
        self.assertEqual(claim_promo(db,1,gift["code"]),sid)
        with self.assertRaises(ValueError):claim_promo(db,2,gift["code"])
        with self.assertRaises(ValueError):manage_promotion(db,10,dict(operation="cancel_gift",id=gift["id"]))
        self.assertEqual(metrics(db)["approved_inr"],0)
