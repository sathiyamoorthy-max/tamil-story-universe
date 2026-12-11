import sqlite3,unittest
from unittest.mock import patch
from store import init
import native_menu as n
import payment_review as r
from preflight import checks
class FullNativeRouteAudit(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11","MINIAPP_URL":"","LIVE_PAYMENTS_ENABLED":"false","ALL_PLAN_STARS_JSON":"{}","COMBO_OFFERS_JSON":"{}"})
    def test_role_routes_and_payment_recovery(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        calls=[]
        def call(method,**kw):
            for row in kw.get("reply_markup",{}).get("inline_keyboard",[]):
                for b in row:
                    if "callback_data" in b:self.assertLessEqual(len(b["callback_data"].encode()),64)
            calls.append((method,kw))
        for uid,codes in [(10,("owner","series:0","storage","reports","staff","global","inbox","sales","exceptions","payments")),(12,("home","account","stories","search","library","plan","orders","packages","alerts","support","tickets"))]:
            for code in codes:
                before=len(calls);n.action(db,uid,call,code);self.assertGreater(len(calls),before,code)
        for code in ("owner","new","series:0","storage","reports","staff","global","inbox","sales","exceptions","payments"):
            with self.assertRaises(ValueError,msg=code):n.action(db,12,call,code)
        n.home(db,11,call)
        self.assertIn("nav:payments",str(calls[-1]))
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
        db.execute("INSERT INTO episodes VALUES(?,1,'fixture','fixture.mp3')",(sid,));db.commit()
        r.set_package(db,10,sid,"monthly",30,50)
        order,stars,_=r.create(db,12,sid,"monthly")
        r.record(db,12,{"currency":"XTR","invoice_payload":order,"total_amount":stars,"telegram_payment_charge_id":"audit-fixture"})
        n.action(db,11,call,"payments")
        self.assertIn("nav:receipt:"+order,str(calls[-1]))
        before=len(calls)
        n.action(db,11,call,"receipt:"+order)
        self.assertEqual(len(calls),before+1)
        self.assertEqual(calls[-1][1]["chat_id"],11)
        self.assertIn("Step 1",str(calls[-1]))
        with self.assertRaises(ValueError):n.action(db,12,call,"receipt:"+order)
        r.approve(db,11,order)
        n.action(db,10,call,"receipt:"+order)
        self.assertIn("Step 2",str(calls[-1]))
        self.assertFalse(db.execute("SELECT paid FROM orders WHERE id=?",(order,)).fetchone()[0])
    def test_preflight(self):
        s=checks({"OWNER_TELEGRAM_ID":"10","MINIAPP_URL":""})
        self.assertTrue(s["chat_only_mode"])
        self.assertTrue(s["owner_id_present"])
