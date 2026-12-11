import sqlite3,unittest
from unittest.mock import patch
from store import init
from payment_review import set_package,create,claim_checkout
from chat_library import card
class CustomerPurchaseTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11","MINIAPP_URL":"https://example.com","LIVE_PAYMENTS_ENABLED":"true","STORY_COVER_FILE_IDS_JSON":"{}"})
    def test_prices_and_checkout(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,));db.execute("INSERT INTO episodes VALUES(?,1,'test','test.mp3')",(sid,));db.commit()
        set_package(db,10,sid,"weekly",15,20)
        calls=[]
        card(db,1,1,sid,lambda method,**kw:calls.append(kw))
        self.assertIn("offer:"+sid+":weekly:20",str(calls[-1]["reply_markup"]))
        with patch.dict("os.environ",{"LIVE_PAYMENTS_ENABLED":"false"}):
            card(db,1,1,sid,lambda method,**kw:calls.append(kw))
            self.assertNotIn("offer:",str(calls[-1]))
        with self.assertRaises(ValueError):create(db,1,sid,"weekly",expected_stars=19)
        a,_,_=create(db,1,sid,"weekly",expected_stars=20)
        b,_,_=create(db,1,sid,"weekly",expected_stars=20)
        self.assertTrue(claim_checkout(db,a,"q1"))
        self.assertTrue(claim_checkout(db,a,"q1"))
        self.assertFalse(claim_checkout(db,b,"q2"))
        db.execute("INSERT INTO grants(user_id,story_id,charge) VALUES(1,?,'life')",(sid,));db.commit()
        with self.assertRaises(ValueError):create(db,1,sid,"weekly")
