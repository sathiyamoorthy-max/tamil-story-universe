import hashlib
import hmac
import json
import os
import tempfile
import time
from contextlib import closing
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import campaigns
import email_auth
import webshop
from store import init,connect,allowed
from website import metrics


class Channels(TestCase):
    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,OWNER_TELEGRAM_ID="10",PAYMENT_ADMIN_IDS="11",
            STORY_DB=str(root/"db"),APP_SECRET="a"*40,WEB_CHECKOUT_ENABLED="true",WEB_PROVIDER_TESTED="true",
            RAZORPAY_KEY_ID="fixture",RAZORPAY_KEY_SECRET="fixture",RAZORPAY_WEBHOOK_SECRET="b"*40))
        db=self.db=self.enterContext(closing(connect(root/"db")))
        init(db)
        self.sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        with db:
            db.execute("UPDATE stories SET licensed=1 WHERE id=?",(self.sid,))
            db.execute("INSERT INTO episodes VALUES(?,1,'digest','sample.mp3')",(self.sid,))
            db.execute("INSERT INTO series_packages VALUES(?,'monthly',100,77,1)",(self.sid,))
        self.calls=[]

    def test_schedule_recheck_and_uncertainty(self):
        db=self.db
        def enqueue(p):return campaigns.schedule(db,10,self.sid,p,500,"approved")
        with self.assertRaises(ValueError):campaigns.schedule(db,11,self.sid,"x",500,"approved")
        key=enqueue("x")
        self.assertEqual(key,enqueue("x"))
        env={"CAMPAIGNS_ENABLED":"true","CAMPAIGN_TESTED":"x,main"}
        def call(*args):
            self.calls.append(args)
            raise TimeoutError()
        campaigns.tick(db,{},call,600)
        self.assertFalse(self.calls)
        for i in range(3):campaigns.tick(db,env,call,600)
        self.assertEqual(len(self.calls),1)
        with self.assertRaises(ValueError):campaigns.reconcile(db,10,key,"retry","do not repeat")
        ok=enqueue("main")
        campaigns.tick(db,env,lambda *a:42,600)
        campaigns.reconcile(db,10,ok,"metrics","provider report",60,5)
        self.assertEqual(db.execute("SELECT clicks FROM campaigns WHERE id=?",(ok,)).fetchone()[0],5)
        held=enqueue("wordpress")
        campaigns.tick(db,env,call,600)
        campaigns.reconcile(db,10,held,"retry","configured")
        self.assertEqual(len(self.calls),1)

    def test_official_payloads(self):
        data={"title":"கதை","caption":"கதை","asset":"https://images.example.org/p.jpg"}
        env={"PINTEREST_BOARD":"123","PINTEREST_TOKEN":"t","WORDPRESS_HOST":"site.example.org",
            "WORDPRESS_TOKEN":"t","X_USER_TOKEN":"t","META_PUBLIC_ASSET_HOST":"images.example.org"}
        def call(url,token,body):
            self.calls.append(url)
            return {"id":"1","data":{"id":"1"}}
        for kind in ["pinterest","wordpress","x"]:
            self.assertEqual(campaigns.publish(kind,data,env,call),"1")
        self.assertTrue(all(x.startswith("https://") for x in self.calls))

    def provider(self,path,data=None):
        if data:
            self.order=data["reference_id"]
            return {"id":"plink_1","reference_id":self.order,"short_url":"https://rzp.io/fixture"}
        if path.startswith("payments/"):
            return {"id":"pay_1","amount":10000,"currency":"INR","status":"captured","amount_refunded":0}
        return {"id":"plink_1","reference_id":self.order,"amount_paid":10000,"amount":10000,
                "currency":"INR","status":"paid","payments":[{"payment_id":"pay_1"}]}

    def test_provider_and_dual_approval(self):
        db=self.db
        with self.assertRaises(ValueError):webshop.create(db,2,self.sid,"monthly",1,self.provider)
        key=webshop.create(db,2,self.sid,"monthly",100,self.provider)["id"]
        with self.assertRaises(ValueError):webshop.verify(db,key,lambda path:dict(self.provider(path),amount=1))
        with self.assertRaises(ValueError):webshop.approve(db,10,key,self.provider)
        self.assertEqual(webshop.approve(db,11,key,self.provider),"verified")
        self.assertFalse(allowed(db,2,self.sid))
        self.assertEqual(webshop.approve(db,10,key,self.provider),"active")
        self.assertEqual(metrics(db)["approved_inr"],100)
        self.assertTrue(allowed(db,2,self.sid))
        self.assertFalse(allowed(db,3,self.sid))
        with self.assertRaises(ValueError):webshop.approve(db,10,key,self.provider)
        body=json.dumps({"event":"refund.processed","payload":{"refund":{"entity":{"payment_id":"pay_1"}}}}).encode()
        with self.assertRaises(ValueError):webshop.event(db,body,"invalid")
        for i in range(2):webshop.event(db,body,hmac.new(b"b"*40,body,hashlib.sha256).hexdigest())
        self.assertFalse(allowed(db,2,self.sid))
        self.assertEqual(metrics(db)["approved_inr"],0)

    def test_registration(self):
        key="m"*40
        ident,code=email_auth.start(self.db,"test@example.com","register",key)
        self.assertFalse(self.db.execute("SELECT 1 FROM email_links").fetchone())
        uid=email_auth.finish(self.db,ident,code,"register",key)
        self.assertTrue(2**52<=uid<2**53)
        self.assertIsNone(email_auth.finish(self.db,ident,code,"register",key))
        self.assertEqual(email_auth.start(self.db,"test@example.com","register",key),(None,None))
        self.assertFalse(allowed(self.db,uid,self.sid))

    def test_reconcile_lost_create_and_missing_refund_without_auto_unlock(self):
        def lost(path,data):
            self.order=data["reference_id"]
            raise TimeoutError()
        db=self.db
        with self.assertRaises(TimeoutError):webshop.create(db,2,self.sid,"monthly",100,lost)
        def lookup(path):
            if path=="payment_links?reference_id="+self.order:return {"payment_links":[{"id":"plink_1"}]}
            return self.provider(path)
        with self.assertRaises(ValueError):
            webshop.reconcile(db,self.order,lambda path:{"payment_links":[]})
        self.assertEqual(webshop.reconcile(db,self.order,lookup),"pending")
        self.assertFalse(allowed(db,2,self.sid))
        webshop.approve(db,11,self.order,self.provider)
        webshop.approve(db,10,self.order,self.provider)
        self.assertTrue(allowed(db,2,self.sid))
        with db:db.execute("UPDATE web_orders SET created=1")
        with patch.dict(os.environ,WEB_RECONCILE_ENABLED="true"):
            self.assertEqual(webshop.tick(db,lambda path:dict(self.provider(path),amount_refunded=500)),"refund_review")
            self.assertIsNone(webshop.tick(db,lambda path:self.fail("already reconciled")))
        self.assertFalse(allowed(db,2,self.sid))

    def test_close_only_confirmed_empty_link(self):
        db=self.db
        key=webshop.create(db,2,self.sid,"monthly",100,self.provider)["id"]
        with self.assertRaises(ValueError):
            webshop.reconcile(db,key,lambda path:dict(self.provider(path),reference_id="wrong"))
        self.assertEqual(webshop.reconcile(db,key,lambda path:dict(self.provider(path),
            status="expired",amount_paid=0,payments=[])),"closed")
        self.assertFalse(allowed(db,2,self.sid))
