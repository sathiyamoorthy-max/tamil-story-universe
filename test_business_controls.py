import sqlite3,unittest
from unittest.mock import patch
from store import init
from business_controls import set_staff,can,set_offer,offers,checkout_valid,staff_list
from payment_review import configured,approve,record,set_package,create
class BusinessControlsTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11","ALL_PLAN_STARS_JSON":"{}","COMBO_OFFERS_JSON":"{}"})
    def test_revocation_and_global_offer(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,));db.execute("INSERT INTO episodes VALUES(?,1,'x','x.mp3')",(sid,));db.commit()
        set_package(db,10,sid,"weekly",15,20)
        o,stars,_=create(db,1,sid,"weekly")
        record(db,1,{"currency":"XTR","invoice_payload":o,"total_amount":stars,"telegram_payment_charge_id":"c"})
        approve(db,11,o)
        with self.assertRaises(ValueError):set_staff(db,11,12,{"review":True,"pricing":True,"reports":True})
        set_staff(db,10,11,{"review":False,"pricing":False,"reports":False})
        self.assertFalse(configured(db));self.assertFalse(can(db,11,"pricing"))
        set_staff(db,10,12,{"review":True,"pricing":False,"reports":False})
        self.assertTrue(configured(db))
        with self.assertRaises(ValueError):approve(db,10,o)
        with self.assertRaises(ValueError):approve(db,11,o)
        approve(db,12,o);self.assertEqual(approve(db,10,o)[0],"active")
        set_offer(db,10,"all","monthly","monthly",100,[],True)
        db.execute("INSERT INTO orders VALUES('allorder',2,'*',100,30,0)");db.commit()
        self.assertTrue(checkout_valid(db,"allorder"))
        set_offer(db,10,"all","monthly","monthly",110,[],True)
        self.assertFalse(checkout_valid(db,"allorder"))
        set_offer(db,10,"all","monthly","monthly",100,[],False)
        self.assertFalse(checkout_valid(db,"allorder"))
        self.assertFalse(offers(db,"all")["monthly"]["enabled"])
        self.assertEqual(len(staff_list(db,10)),2)
