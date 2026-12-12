"""Separate hosted INR checkout. No browser assertion or callback grants access."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import urllib.request
from urllib.parse import urlsplit

import gateway
import owner_controls as controls
import payment_review as review
import renewal_ledger
from business_controls import PLANS


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS web_orders(
       id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, story TEXT REFERENCES stories(id),
       days INTEGER NOT NULL, amount INTEGER NOT NULL, created INTEGER NOT NULL,
       state TEXT NOT NULL, link TEXT UNIQUE, payment TEXT UNIQUE, admin INTEGER, activated INTEGER);
    CREATE INDEX IF NOT EXISTS web_account ON web_orders(user_id,created);
    CREATE TABLE IF NOT EXISTS web_refunds(payment TEXT PRIMARY KEY);
    """)


def enabled(db):
    return (controls.payments_open(db,os.getenv("WEB_CHECKOUT_ENABLED")=="true")
            and os.getenv("WEB_PROVIDER_TESTED")=="true" and review.configured(db)
            and bool(os.getenv("RAZORPAY_KEY_ID")) and bool(os.getenv("RAZORPAY_KEY_SECRET"))
            and len(os.getenv("RAZORPAY_WEBHOOK_SECRET",""))>=32)


def provider(path,data=None):
    auth=(os.environ["RAZORPAY_KEY_ID"]+":"+os.environ["RAZORPAY_KEY_SECRET"]).encode()
    req=urllib.request.Request("https://api.razorpay.com/v1/"+path,
        data=json.dumps(data).encode() if data else None,headers={"Content-Type":"application/json",
        "Authorization":"Basic "+base64.b64encode(auth).decode()})
    with gateway.request(req,timeout=20) as response:return json.loads(response.read(256*1024))


def active(db,uid,sid):
    return review.ready(db,sid) and controls.sale_open(db,sid) and controls.playback_open(db,uid,sid)


def create(db,uid,sid,plan,rupees,call=provider):
    now=int(time.time())
    key=secrets.token_hex(16)
    with db:
        db.execute("BEGIN IMMEDIATE")
        price=db.execute("SELECT rupees FROM series_packages WHERE story_id=? AND plan=? AND enabled=1",(sid,plan)).fetchone()
        if (not enabled(db) or type(rupees)!=int or not price or price[0]!=rupees
                or not active(db,uid,sid) or plan not in PLANS):
            raise ValueError("Checkout unavailable or price changed")
        if db.execute("SELECT COUNT(*) FROM web_orders WHERE user_id=? AND created>?",(uid,now-3600)).fetchone()[0]>=5:
            raise ValueError("Checkout rate limit")
        if db.execute("""SELECT 1 FROM web_orders WHERE user_id=? AND story=? AND
                (state IN ('pending','verified','creating') OR (state='open' AND created>?))""",(uid,sid,now-3600)).fetchone():
            raise ValueError("Check your existing order first")
        db.execute("INSERT INTO web_orders VALUES(?,?,?,?,?,?,'creating',NULL,NULL,NULL,NULL)",
                   (key,uid,sid,PLANS[plan],rupees*100,now))
    obj=call("payment_links",dict(reference_id=key,amount=rupees*100,currency="INR",
        accept_partial=False,description="Tamil Story Universe · "+plan,expire_by=now+3600))
    url=urlsplit(obj["short_url"])
    if (obj["reference_id"]!=key or not re.fullmatch("plink_[a-zA-Z0-9]+",obj["id"])
            or url.scheme!="https" or url.netloc not in ("rzp.io","razorpay.com")):
        raise ValueError("Provider link not confirmed")
    with db:
        db.execute("UPDATE web_orders SET link=?,state='open' WHERE id=?",(obj["id"],key))
    return {"id":key,"url":obj["short_url"]}


def verify(db,key,call=provider):
    row=db.execute("SELECT * FROM web_orders WHERE id=?",(key,)).fetchone()
    if not row or row["state"] not in ("open","pending","verified"):raise ValueError("Unavailable order")
    obj=call("payment_links/"+row["link"])
    if (obj.get("id")!=row["link"] or obj.get("reference_id")!=key or obj.get("status")!="paid"
            or obj.get("amount_paid")!=row["amount"] or obj.get("amount")!=row["amount"]
            or obj.get("currency")!="INR" or len(obj.get("payments") or [])!=1):
        raise ValueError("Provider has not confirmed full payment")
    pid=obj["payments"][0]["payment_id"]
    if not re.fullmatch("pay_[a-zA-Z0-9]+",pid):raise ValueError("Invalid payment reference")
    payment=call("payments/"+pid)
    if (payment.get("id")!=pid or payment.get("status")!="captured" or payment.get("currency")!="INR"
            or payment.get("amount")!=row["amount"] or payment.get("amount_refunded")!=0):
        raise ValueError("Payment unavailable or refunded")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM web_refunds WHERE payment=?",(pid,)).fetchone():raise ValueError("Refund recorded")
        if row["payment"] and row["payment"]!=pid:raise ValueError("Receipt changed")
        db.execute("UPDATE web_orders SET payment=?,state='pending' WHERE id=? AND state='open'",(pid,key))
    return pid


def approve(db,actor,key,call=provider):
    if not review.role(actor,db) or not enabled(db):raise ValueError("Review disabled")
    pid=verify(db,key,call)
    now=int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM web_orders WHERE id=?",(key,)).fetchone()
        uid,sid,days=row["user_id"],row["story"],row["days"]
        role=review.role(actor,db)
        if (not enabled(db) or not active(db,uid,sid) or actor==uid or row["payment"]!=pid
                or row["state"] not in ("pending","verified")):raise ValueError("Cannot approve")
        if role=="admin" and row["state"]=="pending":
            db.execute("UPDATE web_orders SET state='verified',admin=? WHERE id=?",(actor,key))
            controls.audit(db,actor,"web_verified",key,{})
            return "verified"
        if role!="owner" or row["state"]!="verified" or review.role(row["admin"],db)!="admin":
            raise ValueError("Separate admin and owner required")
        prior=renewal_ledger.predecessors(db,uid,sid,now) if days else []
        expires=max([now]+[r[1] for r in prior])+days*86400 if days else None
        charge="web:"+pid
        db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(?,?,?,?)",(uid,sid,expires,charge))
        if days:renewal_ledger.add(db,charge,uid,sid,now,days,prior)
        db.execute("UPDATE web_orders SET state='active',activated=? WHERE id=?",(now,key))
        controls.audit(db,actor,"web_activated",key,{"paise":row["amount"]})
        return "active"


def event(db,raw,signature,call=provider):
    secret=os.getenv("RAZORPAY_WEBHOOK_SECRET","")
    if len(secret)<32 or not signature.isascii() or not hmac.compare_digest(
            signature,hmac.new(secret.encode(),raw,hashlib.sha256).hexdigest()):
        raise ValueError("Invalid signature")
    body=json.loads(raw)
    if body["event"]=="payment_link.paid" and enabled(db):
        key=body["payload"]["payment_link"]["entity"]["reference_id"]
        if db.execute("SELECT 1 FROM web_orders WHERE id=? AND state='open'",(key,)).fetchone():verify(db,key,call)
    if body["event"]=="refund.processed":
        pid=body["payload"]["refund"]["entity"]["payment_id"]
        if not re.fullmatch("pay_[a-zA-Z0-9]+",pid):raise ValueError("Invalid refund")
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO web_refunds VALUES(?)",(pid,))
            row=db.execute("SELECT user_id,story FROM web_orders WHERE payment=?",(pid,)).fetchone()
            if row:
                db.execute("UPDATE web_orders SET state='refund_review' WHERE payment=?",(pid,))
                db.execute("UPDATE grants SET revoked=1 WHERE charge=?",("web:"+pid,))
                renewal_ledger.reconcile(db,*row)
