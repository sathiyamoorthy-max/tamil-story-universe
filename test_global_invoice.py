import unittest,sqlite3
from unittest.mock import patch
from store import init,allowed
from business_controls import set_offer
from release_services import global_invoice,public_offers
from payment_review import claim_checkout
class GlobalInvoiceTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11","LIVE_PAYMENTS_ENABLED":"true","ALL_PLAN_STARS_JSON":"{}","COMBO_OFFERS_JSON":"{}"})
    def test_all_and_combo(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        ids=[x[0] for x in db.execute("SELECT id FROM stories LIMIT 2")]
        for i,sid in enumerate(ids):
            db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
            db.execute("INSERT INTO episodes VALUES(?,1,?,?)",(sid,str(i),str(i)+".mp3"))
        db.commit()
        set_offer(db,10,"all","monthly","monthly",100,[],True)
        set_offer(db,10,"combo","duo","weekly",40,ids,True)
        call=lambda *a,**k:"https://t.me/$test"
        self.assertEqual(len(public_offers(db,1)),2)
        with self.assertRaises(ValueError):global_invoice(db,1,"all","monthly",99,call)
        r=global_invoice(db,1,"combo","duo",40,call)
        self.assertEqual(r["days"],7)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM combo_order_items WHERE order_id=?",(r["order_id"],)).fetchone()[0],2)
        self.assertFalse(allowed(db,1,ids[0]))
        self.assertTrue(claim_checkout(db,r["order_id"],"q"))
        with self.assertRaises(ValueError):global_invoice(db,1,"combo","duo",40,call)
        a=global_invoice(db,1,"all","monthly",100,call)
        self.assertEqual(a["days"],30)
