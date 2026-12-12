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
    CREATE TABLE IF NOT EXISTS web_rechecks(
        id TEXT PRIMARY KEY REFERENCES web_orders(id), checked INTEGER NOT NULL);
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


def reserve(db,uid,sid,plan,rupees,now,state):
    """Lock one quote across web methods inside the caller's write transaction."""
    if not isinstance(sid,str) or not isinstance(plan,str) or plan not in PLANS or type(rupees)!=int:
        raise ValueError("Invalid offer")
    price=db.execute("SELECT rupees FROM series_packages WHERE story_id=? AND plan=? AND enabled=1",(sid,plan)).fetchone()
    if not price or price[0]!=rupees or not active(db,uid,sid):
        raise ValueError("Checkout unavailable or price changed")
    if db.execute("""SELECT 1 FROM grants g WHERE g.user_id=? AND revoked=0 AND expires IS NULL AND
           (story_id IN (?, '*') OR EXISTS (SELECT 1 FROM combo_grant_items i WHERE i.charge=g.charge AND i.story_id=?))""",
           (uid,sid,sid)).fetchone():
        raise ValueError("Lifetime access already active")
    if db.execute("SELECT COUNT(*) FROM web_orders WHERE user_id=? AND created>?",(uid,now-3600)).fetchone()[0]>=5:
        raise ValueError("Checkout rate limit")
    if db.execute("""SELECT 1 FROM web_orders WHERE user_id=? AND story=? AND
            state IN ('open','pending','verified','creating','submitted','bank_checked','held','awaiting_proof','needs_proof')""",(uid,sid)).fetchone():
        raise ValueError("Check your existing order first")
    key=secrets.token_hex(16)
    db.execute("INSERT INTO web_orders(id,user_id,story,days,amount,created,state) VALUES(?,?,?,?,?,?,?)",
               (key,uid,sid,PLANS[plan],rupees*100,now,state))
    return key


def create(db,uid,sid,plan,rupees,call=provider):
    now=int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not enabled(db):raise ValueError("Checkout disabled")
        key=reserve(db,uid,sid,plan,rupees,now,"creating")
    obj=call("payment_links",dict(reference_id=key,amount=rupees*100,currency="INR",
        accept_partial=False,description="Tamil Story Universe · "+plan,expire_by=now+3600))
    url=urlsplit(obj["short_url"])
    if (obj["reference_id"]!=key or not re.fullmatch("plink_[a-zA-Z0-9]+",obj["id"])
            or url.scheme!="https" or url.netloc not in ("rzp.io","razorpay.com")):
        raise ValueError("Provider link not confirmed")
    with db:
        db.execute("UPDATE web_orders SET link=?,state='open' WHERE id=? AND state='creating'",(obj["id"],key))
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
        activate(db,row,"web:"+pid,now)
        controls.audit(db,actor,"web_activated",key,{"paise":row["amount"]})
        return "active"


def activate(db,row,charge,now):
    """Called only after both reviews, inside the locked order transaction."""
    uid,sid,days=row["user_id"],row["story"],row["days"]
    if (not db.in_transaction or row["state"] not in ("verified","bank_checked")
            or days not in PLANS.values() or not active(db,uid,sid)):
        raise ValueError("Unavailable scope")
    prior=renewal_ledger.predecessors(db,uid,sid,now) if days else []
    expires=max([now]+[r[1] for r in prior])+days*86400 if days else None
    db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(?,?,?,?)",(uid,sid,expires,charge))
    if days:renewal_ledger.add(db,charge,uid,sid,now,days,prior)
    if db.execute("UPDATE web_orders SET state='active',activated=? WHERE id=? AND state=?",
                  (now,row["id"],row["state"])).rowcount!=1:
        raise ValueError("Order changed")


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
        record_refund(db,pid)


def record_refund(db,pid):
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT OR IGNORE INTO web_refunds VALUES(?)",(pid,))
        row=db.execute("SELECT user_id,story FROM web_orders WHERE payment=?",(pid,)).fetchone()
        if row:
            db.execute("UPDATE web_orders SET state='refund_review' WHERE payment=?",(pid,))
            db.execute("UPDATE grants SET revoked=1 WHERE charge=?",("web:"+pid,))
            renewal_ledger.reconcile(db,*row)


def reconcile(db,key,call=provider):
    """Read-only provider requests. Recover missed events without granting access."""
    if not isinstance(key,str) or not re.fullmatch("[a-f0-9]{32}",key):
        raise ValueError("Invalid identifier")
    row=db.execute("""SELECT * FROM web_orders w WHERE id=? AND NOT EXISTS
        (SELECT 1 FROM upi_orders u WHERE u.id=w.id)""",(key,)).fetchone()
    if not row or row["state"] not in ("creating","open","pending","verified","active"):
        raise ValueError("Unavailable order")
    if row["state"] in ("active","verified","pending"):
        pid=row["payment"]
        if not pid or not re.fullmatch("pay_[a-zA-Z0-9]+",pid):raise ValueError("Unavailable payment")
        payment=call("payments/"+pid)
        if (payment.get("id")!=pid or payment.get("currency")!="INR" or payment.get("amount")!=row["amount"]
                or type(payment.get("amount_refunded"))!=int):
            raise ValueError("Unexpected payment")
        if payment["amount_refunded"]>0 or payment.get("status")=="refunded":
            record_refund(db,pid)
            return "refund_review"
        if payment.get("status")!="captured":raise ValueError("Check payment")
        return row["state"]
    link=row["link"]
    if not link:
        items=call("payment_links?reference_id="+key).get("payment_links",[])
        if len(items)!=1:raise ValueError("No unique link confirmed")
        link=items[0].get("id")
    if not isinstance(link,str) or not re.fullmatch("plink_[a-zA-Z0-9]+",link):
        raise ValueError("Invalid link")
    obj=call("payment_links/"+link)
    if (obj.get("id")!=link or obj.get("reference_id")!=key or obj.get("currency")!="INR"
            or obj.get("amount")!=row["amount"]):
        raise ValueError("Link mismatch")
    state="open"
    if obj.get("status") in ("expired","cancelled") and obj.get("amount_paid")==0 and not obj.get("payments"):
        state="closed"
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("""UPDATE web_orders SET link=?,state=? WHERE id=? AND state=?
                    AND (link IS NULL OR link=?)""",(link,state,key,row["state"],link)).rowcount!=1:
            raise ValueError("Order changed")
    if obj.get("status")=="paid":
        verify(db,key,call)
        return "pending"
    return state


def tick(db,call=provider):
    if os.getenv("WEB_RECONCILE_ENABLED")!="true" or not enabled(db):return
    now=int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("""SELECT w.id FROM web_orders w LEFT JOIN web_rechecks r USING(id)
            WHERE w.state IN ('creating','open','pending','verified','active')
              AND w.created<=? AND (r.checked IS NULL OR r.checked<=?)
              AND NOT EXISTS (SELECT 1 FROM upi_orders u WHERE u.id=w.id)
            ORDER BY COALESCE(r.checked,0),w.created LIMIT 1""",(now-300,now-3600)).fetchone()
        if not row:return
        db.execute("INSERT OR REPLACE INTO web_rechecks VALUES(?,?)",(row[0],now))
    return reconcile(db,row[0],call)
