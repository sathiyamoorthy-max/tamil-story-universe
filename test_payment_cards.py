import sqlite3,unittest
from unittest.mock import patch
from store import init,allowed
from payment_review import set_package,create,record,approve,hold
from payment_cards import notify
class ReviewCardTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11"})
    def test_sequence_hold_and_cards(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,));db.execute("INSERT INTO episodes VALUES(?,1,'abc','a.mp3')",(sid,));db.commit()
        set_package(db,10,sid,"lifetime",100,77)
        order,stars,_=create(db,1,sid,"lifetime")
        self.assertTrue(record(db,1,{"currency":"XTR","invoice_payload":order,"total_amount":stars,"telegram_payment_charge_id":"testcharge"}))
        with self.assertRaises(ValueError):approve(db,10,order)
        calls=[]
        notify(db,order,lambda method,**kw:calls.append(kw))
        self.assertFalse(any("Step 2" in str(x["reply_markup"]) for x in calls))
        self.assertEqual(approve(db,11,order)[0],"pending")
        notify(db,order,lambda method,**kw:calls.append(kw))
        self.assertTrue(any("Step 2" in str(x["reply_markup"]) for x in calls))
        self.assertFalse(allowed(db,1,sid))
        self.assertEqual(hold(db,10,order),1)
        with self.assertRaises(ValueError):approve(db,10,order)
        self.assertFalse(allowed(db,1,sid))
