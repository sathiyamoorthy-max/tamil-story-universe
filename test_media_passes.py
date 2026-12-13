"""Synthetic access, charge, visibility and owner boundaries."""
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import cover_art
import customer_experience
import manual_upi
import media_passes as passes
import payment_review as review
import release_services
import store
import universe
import website
from test_manual_upi import sample


class MediaPassTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path=self.root/"store.db"
        self.enterContext(patch.dict(os.environ,OWNER_TELEGRAM_ID="10",PAYMENT_ADMIN_IDS="11",
                STORY_DB=str(self.path),APP_SECRET="x"*40,MANUAL_UPI_ENABLED="true",MANUAL_UPI_TESTED="true",
                UPI_PAYEE_VPA="fixture@invalid", UPI_PAYEE_NAME="Test", WEBSITE_HOST="web.example",
                MINIAPP_URL="https://mini.example",ONE_SESSION_ENABLED="false"))
        self.db=db=self.enterContext(closing(store.connect(self.path)))
        store.init(db)
        self.sid=sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        self.now=int(time.time())
        passes.window(db,10,dict(sid=sid,kind="audio",number=2,opens=self.now+3600))
        (self.root/"test.mp3").write_bytes(b"fixture")
        with db:
            db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
            db.executemany("INSERT INTO episodes VALUES(?,?,?,'test.mp3')",[(sid,1,"one"),(sid,2,"two")])
            db.execute("INSERT INTO video_assets VALUES(?,1,'v','vf','vu','-1001',8)",(sid,))
        self.price=dict(sid=sid,plan="monthly",stars=15,rupees=30,enabled=True)
        for kind in passes.KINDS:passes.price(db,10,dict(self.price,kind=kind))

    def courtesy(self,kind,uid=1,ref="gift"):
        passes.courtesy(self.db,10,dict(operation="grant",sid=self.sid,user_id=uid,days=7,reference=ref,kind=kind))

    def can(self,kind="audio",n=1,uid=1,now=None):
        return passes.state(self.db,uid,self.sid,kind,n,now)["allowed"]

    def test_early_expiry_preview_navigation_and_legacy(self):
        with self.db:
            self.db.execute("INSERT INTO grants VALUES(1,?,NULL,'legacy',0)",(self.sid,))
            self.db.execute("INSERT INTO free_previews VALUES(?,'audio',2)",(self.sid,))
        self.assertTrue(self.can("video"))
        self.assertFalse(self.can(n=2))
        self.assertTrue(self.can(n=2,now=self.now+3600))
        self.assertFalse(release_services.preview_allowed(self.db,2,self.sid,"audio",2))
        self.assertIsNone(customer_experience.next_episode(self.db,1,self.sid,"audio",1))
        self.courtesy("advance")
        self.assertTrue(self.can(n=2))
        passes.courtesy(self.db,10,dict(operation="revoke",reference="gift"))
        self.assertFalse(self.can(n=2))
        self.assertTrue(self.can())
        with self.assertRaises(ValueError):
            passes.window(self.db,10,dict(sid=self.sid,kind="audio",number=1,opens=self.now+3600))

    def test_stars_snapshot_renew_and_refund(self):
        for i in (1,2):
            oid,amount,_=review.create(self.db,1,self.sid,"audio-monthly",expected_stars=15)
            self.assertTrue(review.claim_checkout(self.db,oid,"q"+str(i)))
            charge="paid"+str(i)
            self.assertTrue(review.record(self.db,1,dict(telegram_payment_charge_id=charge,
                    currency="XTR",total_amount=amount,invoice_payload=oid)))
            review.approve(self.db,11,oid,self.now)
            if i==1:self.assertFalse(self.can())
            review.approve(self.db,10,oid,self.now)
        self.assertTrue(self.can(now=self.now+59*86400))
        self.assertFalse(self.can("video"))
        self.assertFalse(self.can(n=2))
        store.refund(self.db,"paid1",1)
        self.assertFalse(self.can(now=self.now+30*86400))
        self.assertTrue(self.can(now=self.now+29*86400))
        with self.db:self.db.execute("UPDATE stories SET licensed=0 WHERE id=?",(self.sid,))
        self.assertFalse(self.can())

    def test_advance_and_regular_lifetime_can_coexist(self):
        with self.db:self.db.execute("INSERT INTO grants VALUES(1,?,NULL,'life',0)",(self.sid,))
        with self.assertRaises(ValueError):review.create(self.db,1,self.sid,"audio-monthly")
        order,_,_=review.create(self.db,1,self.sid,"advance-monthly")
        offers=next(s for s in customer_experience.catalogue(self.db,1,True) if s["id"]==self.sid)
        self.assertEqual([x["plan"] for x in offers["packages"]],["advance-monthly"])
        passes.price(self.db,10,dict(self.price,kind="advance",stars=20))
        self.assertFalse(review.claim_checkout(self.db,order,"q"))

    def test_upi_video_price_change_and_refund(self):
        uid=1
        key=manual_upi.create(self.db,uid,self.sid,"video-monthly",30)["id"]
        passes.price(self.db,10,dict(self.price,kind="video",rupees=99))
        evidence=dict(utr="123456789012",paise=3000,confirmed=True,reference=key)
        manual_upi.submit(self.db,uid,key,evidence["utr"],sample())
        self.assertFalse(self.can("video"))
        for actor,op in [(11,"verify"),(10,"approve")]:
            manual_upi.view(self.db,actor,key)
            manual_upi.decide(self.db,actor,key,dict(evidence,operation=op))
        self.assertTrue(self.can("video"))
        self.assertFalse(self.can())
        passes.expense(self.db,10,dict(reference="receipt",category="art",paise=1100))
        report=website.metrics(self.db)
        self.assertEqual(report["methods"],{"UPI":30})
        self.assertEqual(report["expenses_inr"],11)
        manual_upi.decide(self.db,10,key,dict(evidence,operation="refund",refund_reference="987654321012"))
        self.assertFalse(self.can("video"))

    def client(self):
        import app
        self.enterContext(patch.object(app,"DB",str(self.path)))
        self.enterContext(patch.object(app,"MEDIA",self.root))
        client=self.enterContext(app.app.test_client())
        return client

    def login(self,client,uid,method="telegram"):
        with client.session_transaction() as s:
            s.update(uid=uid,method=method,until=self.now+4000)

    def test_owner_controls_and_privacy(self):
        client=self.client()
        endpoint="/api/owner/integrations"
        headers={"X-Story-Action":"library"}
        for uid,method in [(1,"telegram"),(11,"telegram"),(10,"email"),(10,"sms")]:
            self.login(client,uid,method)
            self.assertEqual(client.get(endpoint).status_code,403)
            self.assertEqual(client.get("/api/admin/vault").status_code,403)
            self.assertEqual(client.post(endpoint,json={"operation":"price"},headers=headers).status_code,403)
            self.assertEqual(client.post("/api/owner/covers/"+self.sid,headers=headers).status_code,403)
        self.login(client,10)
        self.assertEqual(client.get(endpoint).status_code,200)
        self.assertEqual(client.post(endpoint,json={}).status_code,403)
        self.assertEqual(client.post(endpoint,json={"operation":"unknown"},headers=headers).status_code,400)
        self.assertEqual(client.get(endpoint,base_url="https://web.example").status_code,404)
        payload=dict(operation="grant",reference="g",sid=self.sid,kind="audio",user_id=1,days=1)
        self.assertEqual(client.post(endpoint,json=payload,headers=headers).status_code,200)
        self.assertEqual(client.post(endpoint,json=payload,headers=headers).status_code,409)
        self.assertEqual(client.get(endpoint).json["customers"][0]["user_id"],1)
        self.login(client,1)
        self.assertNotIn(b"provider_id",client.get("/api/stories").data)

    def test_invalid_owner_references_and_preflight(self):
        import preflight
        self.assertFalse(preflight.checks({"DEALER_KEYS_JSON":"[]"} )["dealer_keys_configured"])
        key="2000"*10
        status=preflight.checks({"DEALER_ROOT":"/exports","DEALER_KEYS_JSON":json.dumps({"-1001":key})})
        self.assertTrue(status["dealer_keys_configured"])
        self.assertNotIn(key,str(status))
        with self.assertRaises(ValueError):passes.courtesy(self.db,10,dict(operation="revoke",reference="paid"))
        with self.assertRaises(ValueError):passes.directory(self.db,11,3)
        with self.assertRaises(ValueError):passes.price(self.db,11,dict(self.price,kind="audio"))

    def test_http_scope_ranges_and_progress(self):
        self.courtesy("audio")
        client=self.client()
        self.login(client,1)
        self.assertEqual(client.get("/api/episodes/"+self.sid).json,[{"number":1}])
        self.assertEqual(client.get("/api/videos/"+self.sid).json,[])
        self.assertEqual(client.get("/watch/"+self.sid+"/1").status_code,403)
        self.assertEqual(client.get("/listen/"+self.sid+"/2").status_code,403)
        with client.get("/listen/"+self.sid+"/1",headers={"Range":"bytes=0-2"}) as r:
            self.assertEqual((r.status_code,r.data),(206,b"fix"))
        with self.assertRaises(PermissionError):
            customer_experience.save(self.db,1,self.sid,"video",1,10)
        passes.courtesy(self.db,10,dict(operation="revoke",reference="gift"))
        self.assertEqual(client.get("/listen/"+self.sid+"/1").status_code,403)

    def test_sanitized_public_thumbnail_and_takedown(self):
        client=self.client()
        self.login(client,10)
        data={"rights":"synthetic cover","cover":(io.BytesIO(sample()),"example.png")}
        response=client.post("/api/owner/covers/"+self.sid,data=data,headers={"X-Story-Action":"library"})
        self.assertEqual(response.status_code,200)
        url="/covers/"+self.sid+".jpg"
        image=client.get(url,base_url="https://web.example")
        self.assertEqual(image.mimetype,"image/jpeg")
        self.assertNotIn(b"private unrelated metadata",image.data)
        with self.assertRaises(ValueError):cover_art.save(self.db,10,self.sid,"test",b"corrupt")
        with self.db:self.db.execute("UPDATE stories SET licensed=0 WHERE id=?",(self.sid,))
        self.assertEqual(client.get(url).status_code,404)

    def test_long_serial_canon_and_legacy_seal(self):
        prev=self.root/"1000"
        prev.mkdir()
        state=universe.context(prev,{"day":1000})
        for key in ("species","powers","costumes"):state["facts"].pop(key)
        raw=json.dumps(state).encode()
        (prev/"universe.json").write_bytes(raw)
        (prev/"approved").touch()
        (prev/"canon.sha256").write_text(hashlib.sha256(raw).hexdigest())
        plan=universe.validate({"species":{"கிளி":"பறவை"},"powers":{"தாரா":"ஒளி"},"costumes":{"தாரா":"நீலம்"}})
        nxt=universe.context(self.root/"1001",plan)
        self.assertEqual(nxt["facts"]["powers"]["தாரா"],"ஒளி")
        self.assertEqual((prev/"universe.json").read_bytes(),raw)
