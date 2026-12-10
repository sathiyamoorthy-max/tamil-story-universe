"""Explicit opt-in Telegram recurring 30-day Stars subscription.
Separate from calendar-month passes. Never auto-charge through our own code.
"""
import time,uuid

PERIOD=2592000

def init_recurring(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS recurring_subscriptions(id TEXT PRIMARY KEY,user_id INTEGER NOT NULL,stars INTEGER NOT NULL CHECK(stars BETWEEN 1 AND 10000),created INTEGER NOT NULL,state TEXT NOT NULL,first_charge TEXT UNIQUE,checkout_id TEXT);
    CREATE TABLE IF NOT EXISTS recurring_receipts(charge TEXT PRIMARY KEY,subscription_id TEXT REFERENCES recurring_subscriptions(id),stars INTEGER NOT NULL,expiry INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS recurring_user ON recurring_subscriptions(user_id,state);
    """)

def create(db,uid,stars,now=None):
    now=int(time.time()) if now is None else now
    if type(stars)!=int or not 1<=stars<=10000:raise ValueError("Subscription price unavailable")
    with db:
        db.execute("BEGIN IMMEDIATE")
        # Only unaccepted invoice links can expire locally. Never replace an uncertain checkout.
        db.execute("UPDATE recurring_subscriptions SET state='expired' WHERE user_id=? AND state='link' AND created<=?",(uid,now-900))
        if db.execute("SELECT 1 FROM recurring_subscriptions WHERE user_id=? AND state IN ('link','checkout','active')",(uid,)).fetchone():
            raise ValueError("Existing subscription or checkout; use status or cancel")
        if db.execute("SELECT 1 FROM grants WHERE user_id=? AND story_id='*' AND revoked=0 AND (expires IS NULL OR expires>?)",(uid,now)).fetchone():raise ValueError("Existing all-story access")
        ident="sub_"+uuid.uuid4().hex
        db.execute("INSERT INTO recurring_subscriptions VALUES(?,?,?,?,'link',NULL,NULL)",(ident,uid,stars,now))
    return ident

def precheckout(db,q,enabled,now=None):
    now=int(time.time()) if now is None else now
    if not enabled or q.get("currency")!="XTR":return False
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM recurring_subscriptions WHERE id=? AND user_id=? AND stars=?",(q["invoice_payload"],q["from"]["id"],q["total_amount"])).fetchone()
        if not row:return False
        if row["state"]=="checkout":return row["checkout_id"]==q["id"]
        if row["state"]!="link" or now>=row["created"]+900:return False
        if db.execute("SELECT 1 FROM grants WHERE user_id=? AND story_id='*' AND revoked=0 AND (expires IS NULL OR expires>?)",(row["user_id"],now)).fetchone():return False
        if not db.execute("SELECT 1 FROM stories s JOIN episodes e ON e.story_id=s.id WHERE s.licensed=1 LIMIT 1").fetchone():return False
        db.execute("UPDATE recurring_subscriptions SET state='checkout',checkout_id=? WHERE id=?",(q["id"],row["id"]))
        return True

def receipt(db,uid,p,event_date):
    if p.get("currency")!="XTR" or p.get("is_recurring") is not True:return False
    expiry=p.get("subscription_expiration_date");charge=p.get("telegram_payment_charge_id")
    if type(expiry)!=int or not isinstance(charge,str) or not charge or type(event_date)!=int or not event_date<expiry<=event_date+PERIOD+86400:return False
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM recurring_subscriptions WHERE id=? AND user_id=? AND stars=?",(p.get("invoice_payload"),uid,p.get("total_amount"))).fetchone()
        if not row:return False
        old=db.execute("SELECT * FROM recurring_receipts WHERE charge=?",(charge,)).fetchone()
        if old:return old["subscription_id"]==row["id"] and old["expiry"]==expiry
        if db.execute("SELECT 1 FROM refunds WHERE charge=?",(charge,)).fetchone():return False
        if db.execute("SELECT 1 FROM grants WHERE charge=?",(charge,)).fetchone():return False
        if row["first_charge"] is None:
            if p.get("is_first_recurring") is not True or row["state"]!="checkout":return False
            db.execute("UPDATE recurring_subscriptions SET first_charge=?,state='active' WHERE id=?",(charge,row["id"]))
        elif p.get("is_first_recurring") is True:return False
        elif row["state"] not in ("active","canceled"):return False
        db.execute("INSERT INTO recurring_receipts VALUES(?,?,?,?)",(charge,row["id"],row["stars"],expiry))
        db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(?,'*',?,?)",(uid,expiry,charge))
        return True

def cancel(db,uid,call):
    row=db.execute("SELECT * FROM recurring_subscriptions WHERE user_id=? AND state IN ('link','checkout','active') ORDER BY created DESC LIMIT 1",(uid,)).fetchone()
    if not row:return False
    if row["state"]=="checkout":raise ValueError("Payment confirmation pending; contact support")
    if row["state"]=="active":
        if not row["first_charge"]:raise ValueError("Missing subscription identifier")
        if call("editUserStarSubscription",user_id=uid,telegram_payment_charge_id=row["first_charge"],is_canceled=True) is not True:
            raise ValueError("Cancellation not confirmed")
    with db:db.execute("UPDATE recurring_subscriptions SET state='canceled' WHERE id=? AND user_id=?",(row["id"],uid))
    return True
