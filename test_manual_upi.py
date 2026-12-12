"""All money, bank confirmations, screenshots and identities are synthetic."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import BytesIO
import os
from pathlib import Path
import tempfile
import time
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from PIL import Image, PngImagePlugin

import business_controls as business
import manual_upi as upi
import owner_controls
import payment_review
import renewal_ledger
import store
import website
import webshop


def sample(colour="navy", size=(360, 480)):
    out = BytesIO()
    meta = PngImagePlugin.PngInfo()
    meta.add_text("Remove", "private unrelated metadata")
    Image.new("RGB", size, colour).save(out, "PNG", pnginfo=meta)
    return out.getvalue()


class ManualUPI(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "db"
        self.enterContext(patch.dict(os.environ, OWNER_TELEGRAM_ID="10", PAYMENT_ADMIN_IDS="11,12",
            STORY_DB=str(self.path), APP_SECRET="a"*40, MANUAL_UPI_ENABLED="true", MANUAL_UPI_TESTED="true",
            UPI_PAYEE_VPA="fixture@invalid", UPI_PAYEE_NAME="Test & Co", WEBSITE_HOST="web.example",
            MINIAPP_URL="https://mini.example", ONE_SESSION_ENABLED="false", WEB_CHECKOUT_ENABLED="false"))
        db = self.db = self.enterContext(closing(store.connect(self.path)))
        store.init(db)
        self.sid = db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        with db:
            db.execute("UPDATE stories SET licensed=1 WHERE id=?", (self.sid,))
            db.execute("INSERT INTO episodes VALUES(?,1,'fixture','fixture.mp3')", (self.sid,))
        payment_review.set_package(db, 10, self.sid, "monthly", 30, 50)
        self.utr = "012345678901"

    def order(self, uid=1):
        return upi.create(self.db, uid, self.sid, "monthly", 30)["id"]

    def proof(self):
        key = self.order()
        upi.submit(self.db, 1, key, self.utr, sample())
        return key

    def evidence(self, key, op="verify"):
        return dict(operation=op, reference=key, utr=self.utr, paise=3000, confirmed=True)

    def verify(self, key):
        image = upi.view(self.db, 11, key)
        self.assertEqual(Image.open(BytesIO(image)).format, "JPEG")
        self.assertNotIn(b"private unrelated metadata", image)
        self.assertEqual(upi.decide(self.db, 11, key, self.evidence(key))["state"], "bank_checked")
        self.assertFalse(store.allowed(self.db, 1, self.sid))

    def test_gates_and_locked_qr(self):
        for changes in [dict(MANUAL_UPI_TESTED="false"),dict(MANUAL_UPI_ENABLED="false"),
                        dict(UPI_PAYEE_VPA="bad&am=1"),dict(PAYMENT_ADMIN_IDS="10")]:
            with patch.dict(os.environ, changes), self.assertRaises(ValueError):
                self.order()
        for value in [1,True,"30",30.0]:
            with self.assertRaises(ValueError):
                upi.create(self.db, 1, self.sid, "monthly", value)
        with self.assertRaises(ValueError):self.order(10)
        key = self.order()
        with self.assertRaises(ValueError):self.order()
        payment_review.set_package(self.db, 10, self.sid, "monthly", 60, 50)
        row = upi.lookup(self.db, key)
        params = parse_qs(urlsplit(upi.uri(row)).query)
        self.assertEqual(params, dict(pa=["fixture@invalid"],pn=["Test & Co"],tr=[key],
                                      tn=["TSU "+key],am=["30.00"],cu=["INR"]))
        self.assertEqual(Image.open(BytesIO(upi.qr(self.db, 1, key))).format,"PNG")
        with self.assertRaises(ValueError):upi.qr(self.db, 2, key)
        with patch.dict(os.environ, UPI_PAYEE_VPA="other@invalid"), self.assertRaises(ValueError):
            upi.qr(self.db, 1, key)
        with patch("manual_upi.time.time",return_value=row["created"]+upi.PAY_WINDOW):
            with self.assertRaises(ValueError):upi.qr(self.db, 1, key)
            upi.submit(self.db, 1, key, self.utr, sample())
        self.assertFalse(store.allowed(self.db, 1, self.sid))

    def test_stale_orders_and_cross_method(self):
        key = self.order()
        with patch.object(webshop,"enabled",return_value=True),self.assertRaises(ValueError):
            webshop.create(self.db,1,self.sid,"monthly",30,lambda *_:self.fail("duplicate provider call"))
        upi.maintain(self.db, int(time.time())+upi.PROOF_WINDOW)
        with self.assertRaises(ValueError):upi.submit(self.db,1,key,self.utr,sample())
        self.assertEqual(upi.lookup(self.db,key)["state"],"expired")
        self.assertNotEqual(self.order(),key)

    def test_evidence_reuse_validation_and_privacy(self):
        key = self.order()
        for value in ["",None,"123456","1234567890123","0"*12,"௧"*12,"1"*11+"!"]:
            with self.assertRaises(ValueError):upi.submit(self.db,1,key,value,sample())
        for raw in [b"<svg/>", b"bad", sample()[:50], sample(size=(1,1)), b"x"*(upi.MAX_BYTES+1)]:
            with self.assertRaises(ValueError):upi.submit(self.db,1,key,self.utr,raw)
        with self.assertRaises(ValueError):upi.submit(self.db,2,key,self.utr,sample())
        upi.submit(self.db,1,key,self.utr,sample())
        with self.assertRaises(ValueError):upi.submit(self.db,1,key,self.utr,sample())
        with self.assertRaises(ValueError):upi.view(self.db,2,key)
        other=self.order(2)
        for value,raw in [(self.utr,sample("red")),("123456789012",sample())]:
            with self.assertRaises(ValueError):upi.submit(self.db,2,other,value,raw)
        result=list(upi.customer_orders(self.db,1))
        self.assertEqual(result[0]["utr_tail"],"8901")
        self.assertNotIn(self.utr,str(result))
        self.assertNotIn(self.utr,str(business.audit_rows(self.db,10)))
        self.assertNotIn(key,str(list(upi.customer_orders(self.db,2))))
        self.assertEqual(upi.lookup(self.db,other)["state"],"awaiting_proof")

    def test_bank_match_two_people_and_revocation(self):
        key=self.proof()
        with self.assertRaises(ValueError):upi.decide(self.db,11,key,self.evidence(key))
        upi.view(self.db,10,key)
        with self.assertRaises(ValueError):upi.decide(self.db,10,key,self.evidence(key,"approve"))
        upi.view(self.db,11,key)
        for change in [dict(confirmed=1),dict(paise=30),dict(utr="111111111111"),dict(reference="other")]:
            with self.assertRaises(ValueError):upi.decide(self.db,11,key,{**self.evidence(key),**change})
        owner_controls.set_payments(self.db,10,False)
        with self.assertRaises(ValueError):upi.decide(self.db,11,key,self.evidence(key))
        owner_controls.set_payments(self.db,10,True)
        self.verify(key)
        with self.assertRaises(ValueError):upi.decide(self.db,11,key,self.evidence(key,"approve"))
        business.set_staff(self.db,10,11,dict(review=False,pricing=False,reports=False))
        with self.assertRaises(ValueError):upi.view(self.db,11,key)
        with self.assertRaises(ValueError):upi.decide(self.db,10,key,self.evidence(key,"approve"))
        upi.view(self.db,12,key)
        upi.decide(self.db,12,key,self.evidence(key))
        with self.db:self.db.execute("UPDATE stories SET licensed=0 WHERE id=?",(self.sid,))
        with self.assertRaises(ValueError):upi.decide(self.db,10,key,self.evidence(key,"approve"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM grants").fetchone()[0],0)

    def test_correct_evidence_without_second_payment(self):
        key=self.proof()
        self.verify(key)
        upi.decide(self.db,10,key,dict(operation="request_proof",reason="unclear"))
        with self.assertRaises(ValueError):upi.qr(self.db,1,key)
        with self.assertRaises(ValueError):self.order()
        with self.assertRaises(ValueError):upi.submit(self.db,2,key,self.utr,sample("red"))
        upi.submit(self.db,1,key,self.utr,sample("red"))
        self.assertIsNone(upi.lookup(self.db,key)["admin"])
        with self.assertRaises(ValueError):upi.decide(self.db,11,key,self.evidence(key))
        self.verify(key)

    def test_hold_reopen_reject(self):
        key=self.proof()
        self.verify(key)
        upi.decide(self.db,10,key,dict(operation="hold",reason="unclear"))
        with self.assertRaises(ValueError):upi.decide(self.db,10,key,self.evidence(key,"approve"))
        with self.assertRaises(ValueError):upi.decide(self.db,11,key,dict(operation="reject",reason="unclear"))
        upi.decide(self.db,10,key,dict(operation="reopen"))
        with self.assertRaises(ValueError):upi.decide(self.db,11,key,self.evidence(key))
        upi.decide(self.db,10,key,dict(operation="reject",reason="no_credit"))
        self.assertEqual(list(upi.customer_orders(self.db,1))[0]["reason"],"no_credit")
        self.assertFalse(store.allowed(self.db,1,self.sid))

    def test_concurrent_approval_refund_and_retention(self):
        key=self.proof()
        self.verify(key)
        upi.view(self.db,10,key)
        def approve(_):
            with closing(store.connect(self.path)) as db:
                try:return upi.decide(db,10,key,self.evidence(key,"approve"))["state"]
                except ValueError:return "denied"
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(approve,range(2)),["active","denied"])
        self.assertTrue(store.allowed(self.db,1,self.sid))
        self.assertFalse(store.allowed(self.db,2,self.sid))
        report=website.metrics(self.db)
        self.assertEqual(report["approved_inr"],30)
        self.assertEqual(report["upi"]["orders"],1)
        upi.maintain(self.db,int(time.time())+upi.RETENTION+1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM upi_images").fetchone()[0],0)
        now=int(time.time())
        with self.db:
            self.db.execute("INSERT INTO grants VALUES(1,?,?,?,0)",(self.sid,now+37*86400,"web:later"))
            renewal_ledger.add(self.db,"web:later",1,self.sid,now,7,[("upi:"+key,now+30*86400)])
        data=dict(self.evidence(key,"refund"),refund_reference="111222333444")
        with self.assertRaises(ValueError):upi.decide(self.db,11,key,data)
        upi.decide(self.db,10,key,data)
        with self.assertRaises(ValueError):upi.decide(self.db,10,key,data)
        self.assertEqual(website.metrics(self.db)["approved_inr"],0)
        self.assertTrue(store.allowed(self.db,1,self.sid,now+6*86400))
        self.assertFalse(store.allowed(self.db,1,self.sid,now+7*86400))

    def test_price_approval_and_yearly(self):
        db=self.db
        def propose(value):
            self.assertEqual(payment_review.set_package(db,11,self.sid,"monthly",value,66),"proposed")
            return db.execute("SELECT id FROM price_proposals").fetchone()[0]
        first=propose(57)
        latest=propose(58)
        with self.assertRaises(ValueError):payment_review.decide_price(db,10,first,True)
        with self.assertRaises(ValueError):payment_review.decide_price(db,11,latest,True)
        self.assertEqual(payment_review.packages(db,self.sid)[0]["rupees"],30)
        payment_review.decide_price(db,10,latest,True)
        self.assertEqual(payment_review.packages(db,self.sid)[0]["rupees"],58)
        payment_review.set_package(db,10,self.sid,"yearly",150,199)
        key,stars,days=payment_review.create(db,1,self.sid,"yearly")
        self.assertEqual(days,365)
        self.assertTrue(payment_review.claim_checkout(db,key,"query"))
        payment_review.record(db,1,dict(currency="XTR",invoice_payload=key,total_amount=stars,telegram_payment_charge_id="annual"))
        payment_review.approve(db,11,key,100)
        payment_review.approve(db,10,key,101)
        self.assertTrue(store.allowed(db,1,self.sid,100+365*86400))
        self.assertFalse(store.allowed(db,1,self.sid,101+365*86400))

    def test_ledger_migration(self):
        with closing(store.connect(":memory:")) as db:
            db.executescript("""
            CREATE TABLE grants(charge TEXT PRIMARY KEY);
            INSERT INTO grants VALUES('a'),('b');
            CREATE TABLE renewal_ledger(charge TEXT PRIMARY KEY REFERENCES grants(charge),user_id INTEGER,
              scope TEXT,approved_at INTEGER,duration_days INTEGER CHECK(duration_days IN (7,30)));
            INSERT INTO renewal_ledger VALUES('a',1,'s',0,7),('b',1,'s',1,30);
            CREATE TABLE renewal_dependencies(charge TEXT REFERENCES renewal_ledger(charge),
              predecessor TEXT REFERENCES grants(charge),PRIMARY KEY(charge,predecessor));
            INSERT INTO renewal_dependencies VALUES('b','a');
            """)
            renewal_ledger.init_ledger(db)
            renewal_ledger.init_ledger(db)
            self.assertEqual(list(map(tuple,db.execute("SELECT * FROM renewal_dependencies"))),[("b","a")])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(),[])

    def test_host_and_http_limits(self):
        import app
        self.enterContext(patch.object(app,"DB",str(self.path)))
        client=app.app.test_client()
        web="https://web.example"
        mini="https://mini.example"
        def login(host,uid,method):
            with client.session_transaction(base_url=host) as s:s.update(uid=uid,until=4102444800,method=method)
        payload=dict(story=self.sid,plan="monthly",rupees=30)
        headers={"X-Story-Action":"library"}
        self.assertEqual(client.post("/web/upi",base_url=mini).status_code,404)
        self.assertEqual(client.get("/api/admin/upi",base_url=web).status_code,404)
        self.assertEqual(client.post("/web/upi",base_url=web).status_code,401)
        login(web,1,"email")
        self.assertEqual(client.post("/web/upi",base_url=web,json=payload).status_code,403)
        key=client.post("/web/upi",base_url=web,json=payload,headers=headers).json["id"]
        path="/web/upi/"+key
        login(web,2,"email")
        self.assertEqual(client.get(path+"/qr",base_url=web).status_code,404)
        login(web,1,"email")
        self.assertEqual(client.get(path+"/qr",base_url=web).mimetype,"image/png")
        def upload(data,mime="image/png"):
            return client.post(path+"/proof",base_url=web,headers={**headers,"X-Order-UTR":self.utr},
                               data=data,content_type=mime)
        self.assertEqual(upload(b"bad","image/svg+xml").status_code,415)
        self.assertEqual(upload(b"x"*(upi.MAX_BYTES+1)).status_code,413)
        self.assertEqual(upload(sample()).status_code,200)
        login(mini,11,"email")
        self.assertEqual(client.get("/api/admin/upi",base_url=mini).status_code,403)
        login(mini,11,"telegram")
        image=client.post("/api/admin/upi/"+key+"/proof",base_url=mini,json={},headers=headers)
        self.assertEqual(image.mimetype,"image/jpeg")
        self.assertEqual(image.headers["Cache-Control"],"no-store")
        self.assertEqual(client.post("/api/admin/upi/"+key,base_url=mini,json={"x":"x"*16384},
                                     headers=headers).status_code,413)
