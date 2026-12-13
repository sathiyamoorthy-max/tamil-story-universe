"""Owner + independent admin review of genuine Telegram Stars receipts.
User-provided screenshots and transaction numbers cannot grant access.
"""
from business_controls import duration as term_days, DURATIONS
import os,time,uuid
from business_controls import PLANS
def init_review(db):
    # Migrate the legacy CHECK constraint without losing configured prices.
    old=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='series_packages'").fetchone()
    if old and "'yearly'" not in old[0]:
        with db:
            db.execute("BEGIN IMMEDIATE")
            # Another service may have migrated while this connection waited for the lock.
            current=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='series_packages'").fetchone()
            if current and "'yearly'" not in current[0]:
                db.execute("ALTER TABLE series_packages RENAME TO series_packages_legacy")
                db.execute("CREATE TABLE series_packages(story_id TEXT REFERENCES stories(id),plan TEXT CHECK(plan IN ('weekly','monthly','yearly','lifetime')),rupees INTEGER NOT NULL CHECK(rupees>0),stars INTEGER NOT NULL CHECK(stars>0),enabled INTEGER NOT NULL DEFAULT 1,PRIMARY KEY(story_id,plan))")
                db.execute("INSERT INTO series_packages SELECT * FROM series_packages_legacy")
                db.execute("DROP TABLE series_packages_legacy")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS series_packages(story_id TEXT REFERENCES stories(id),plan TEXT CHECK(plan IN ('weekly','monthly','yearly','lifetime')),rupees INTEGER NOT NULL CHECK(rupees>0),stars INTEGER NOT NULL CHECK(stars>0),enabled INTEGER NOT NULL DEFAULT 1,PRIMARY KEY(story_id,plan));
    CREATE TABLE IF NOT EXISTS price_proposals(
        id TEXT PRIMARY KEY, story_id TEXT REFERENCES stories(id), plan TEXT NOT NULL,
        rupees INTEGER NOT NULL, stars INTEGER NOT NULL, proposer INTEGER NOT NULL,
        created INTEGER NOT NULL, UNIQUE(story_id,plan));
    CREATE TABLE IF NOT EXISTS payment_review(order_id TEXT PRIMARY KEY REFERENCES orders(id),user_id INTEGER NOT NULL,stars INTEGER NOT NULL,charge TEXT UNIQUE NOT NULL,received INTEGER NOT NULL,state TEXT NOT NULL DEFAULT 'pending',admin_by INTEGER,owner_by INTEGER,activated INTEGER);
    CREATE TABLE IF NOT EXISTS checkout_claims(order_id TEXT PRIMARY KEY REFERENCES orders(id),query_id TEXT UNIQUE NOT NULL);
    CREATE INDEX IF NOT EXISTS payment_review_activated ON payment_review(activated);
    CREATE TABLE IF NOT EXISTS payment_refund_requests(
        order_id TEXT PRIMARY KEY REFERENCES orders(id), requested_by INTEGER NOT NULL,
        reason TEXT NOT NULL, requested_at INTEGER NOT NULL
    );
    """)
def identities(db=None):
    from business_controls import bootstrap,staff_map
    owner,_=bootstrap()
    return owner,{uid for uid,p in staff_map(db).items() if p["review"]}
def role(uid,db=None):
    owner,admins=identities(db)
    if type(uid)!=int or uid<=0:return None
    return "owner" if uid==owner else "admin" if uid in admins else None
def configured(db=None):
    owner,admins=identities(db)
    return owner is not None and bool(admins)
def publish_price(db,actor,sid,plan,rupees,stars):
    from owner_controls import ensure,audit
    ensure(db,sid)
    db.execute("""INSERT INTO series_packages VALUES(?,?,?,?,1)
        ON CONFLICT(story_id,plan) DO UPDATE SET rupees=excluded.rupees,stars=excluded.stars""",
        (sid,plan,rupees,stars))
    db.execute("UPDATE story_controls SET managed_packages=1 WHERE story_id=?",(sid,))
    db.execute("DELETE FROM price_proposals WHERE story_id=? AND plan=?",(sid,plan))
    audit(db,actor,"package_price",sid,{"plan":plan,"rupees":rupees,"stars":stars})


def set_package(db,actor,sid,plan,rupees,stars):
    from business_controls import can
    from owner_controls import audit
    if (not isinstance(sid,str) or not isinstance(plan,str) or plan not in PLANS
            or type(rupees)!=int or type(stars)!=int or not 1<=rupees<=1000000 or not 1<=stars<=100000):
        raise ValueError("Invalid price or plan")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not can(db,actor,"pricing"):raise ValueError("Pricing permission required")
        if not db.execute("SELECT 1 FROM stories WHERE id=?",(sid,)).fetchone():raise ValueError("Unknown story")
        if role(actor,db)=="owner":
            publish_price(db,actor,sid,plan,rupees,stars)
            return "published"
        key=uuid.uuid4().hex
        db.execute("INSERT OR REPLACE INTO price_proposals VALUES(?,?,?,?,?,?,?)",
                   (key,sid,plan,rupees,stars,actor,int(time.time())))
        audit(db,actor,"price_proposed",sid,{"id":key,"plan":plan,"rupees":rupees,"stars":stars})
        return "proposed"


def decide_price(db,actor,key,approve):
    from owner_controls import audit,owner
    from business_controls import can
    owner(actor)
    if not isinstance(key,str) or type(approve)!=bool:raise ValueError("Invalid decision")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM price_proposals WHERE id=?",(key,)).fetchone()
        if not row:raise ValueError("Proposal changed")
        if approve:
            if row["proposer"]==actor or not can(db,row["proposer"],"pricing"):
                raise ValueError("Pricing permission revoked")
            publish_price(db,actor,row["story_id"],row["plan"],row["rupees"],row["stars"])
        else:
            db.execute("DELETE FROM price_proposals WHERE id=?",(key,))
        audit(db,actor,"price_approved" if approve else "price_rejected",key,{"proposer":row["proposer"]})


def packages(db,sid):
    from owner_controls import sale_open
    if not sale_open(db,sid):return []
    return [dict(r) for r in db.execute("SELECT plan,rupees,stars FROM series_packages WHERE story_id=? AND enabled=1 ORDER BY plan",(sid,))]
def ready(db,sid):
    return bool(db.execute("SELECT 1 FROM stories s WHERE s.id=? AND s.licensed=1 AND (EXISTS(SELECT 1 FROM visible_audio e WHERE e.story_id=s.id) OR EXISTS(SELECT 1 FROM visible_video v WHERE v.story_id=s.id))",(sid,)).fetchone())
def create(db,uid,sid,plan,calendar=False,expected_stars=None):
    if not configured(db):raise ValueError("Two distinct reviewers must be configured")
    with db:
        db.execute("BEGIN IMMEDIATE")
        import media_passes
        scope,period,_,amount=media_passes.quote(db,uid,sid,plan)
        from owner_controls import sale_open,playback_open
        if not ready(db,sid) or not sale_open(db,sid) or not playback_open(db,uid,sid):raise ValueError("Package unavailable")
        if expected_stars is not None and amount!=expected_stars:raise ValueError("Price changed. Reopen the story to review the current price.")
        if db.execute("SELECT 1 FROM payment_review WHERE user_id=? AND state='pending' AND order_id IN (SELECT id FROM orders WHERE story_id=?)",(uid,sid)).fetchone():raise ValueError("Payment already under review")
        order=uuid.uuid4().hex
        days=term_days(db,period)
        db.execute("INSERT INTO orders VALUES(?,?,?,?,?,0)",(order,uid,sid,amount,days))
        media_passes.remember(db,order,"stars",sid,scope,period)
        return order,amount,days
def claim_checkout(db,order,query):
    with db:
        db.execute("BEGIN IMMEDIATE")
        old=db.execute("SELECT query_id FROM checkout_claims WHERE order_id=?",(order,)).fetchone()
        if old:return old[0]==query
        target=db.execute("SELECT user_id,story_id,paid FROM orders WHERE id=?",(order,)).fetchone()
        if not target or target["paid"]:return False
        from release_services import invoice_fresh
        if not invoice_fresh(db,order):return False
        from business_controls import checkout_valid
        if not checkout_valid(db,order):return False
        from owner_controls import sale_open,playback_open,row
        scope=target["story_id"]
        if scope=="*":
            if not any(sale_open(db,x[0]) for x in db.execute("SELECT id FROM stories WHERE licensed=1")):return False
        elif scope.startswith("combo:"):
            if not all(sale_open(db,x[0]) and playback_open(db,target["user_id"],x[0]) for x in db.execute("SELECT story_id FROM combo_order_items WHERE order_id=?",(order,))):return False
        else:
            if not sale_open(db,scope) or not playback_open(db,target["user_id"],scope):return False
            from media_passes import valid_checkout
            current=valid_checkout(db,order)
            if current is False:return False
            if current is None and row(db,scope)["managed_packages"]:
                offer=db.execute("SELECT 1 FROM series_packages s JOIN orders o ON o.story_id=s.story_id WHERE o.id=? AND s.enabled=1 AND s.stars=o.stars AND s.plan=CASE o.days WHEN 7 THEN 'weekly' WHEN 28 THEN 'monthly' WHEN 29 THEN 'monthly' WHEN 30 THEN 'monthly' WHEN 31 THEN 'monthly' WHEN -1 THEN 'monthly' WHEN 365 THEN 'yearly' WHEN 0 THEN 'lifetime' END",(order,)).fetchone()
                if not offer:return False
        if db.execute("SELECT 1 FROM orders o JOIN checkout_claims c ON c.order_id=o.id LEFT JOIN payment_review p ON p.order_id=o.id WHERE o.user_id=? AND o.story_id=? AND o.id<>? AND o.paid=0 AND (p.state IS NULL OR p.state IN ('pending','held'))",(target["user_id"],target["story_id"],order)).fetchone():return False
        db.execute("INSERT INTO checkout_claims VALUES(?,?)",(order,query))
        return True
def record(db,uid,p,now=None):
    now=int(time.time()) if now is None else now
    charge=p.get("telegram_payment_charge_id");order=p.get("invoice_payload");stars=p.get("total_amount")
    if p.get("currency")!="XTR" or not isinstance(charge,str) or not charge or type(stars)!=int or stars<=0 or not isinstance(order,str):return False
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM orders WHERE id=? AND user_id=? AND stars=?",(order,uid,stars)).fetchone()
        if not row or db.execute("SELECT 1 FROM refunds WHERE charge=?",(charge,)).fetchone():return False
        prev=db.execute("SELECT * FROM payment_review WHERE order_id=?",(order,)).fetchone()
        if prev:return prev["charge"]==charge and prev["user_id"]==uid and prev["state"]!="refunded"
        if row["paid"] or db.execute("SELECT 1 FROM grants WHERE charge=?",(charge,)).fetchone() or db.execute("SELECT 1 FROM payment_review WHERE charge=?",(charge,)).fetchone():return False
        db.execute("INSERT INTO payment_review(order_id,user_id,stars,charge,received) VALUES(?,?,?,?,?)",(order,uid,stars,charge,now))
        return True
def approve(db,actor,order,now=None):
    from renewal_ledger import predecessors,add
    now=int(time.time()) if now is None else now
    from owner_controls import audit
    with db:
        db.execute("BEGIN IMMEDIATE")
        r=role(actor,db)
        if not configured(db) or not r:raise ValueError("Independent reviewers required")
        row=db.execute("SELECT p.*,o.story_id,o.days,o.paid FROM payment_review p JOIN orders o ON o.id=p.order_id WHERE p.order_id=?",(order,)).fetchone()
        if not row:raise ValueError("Payment not found")
        if row["state"]=="active":return "active",row["user_id"]
        if row["state"]!="pending" or row["paid"] or actor==row["user_id"]:raise ValueError("Payment cannot be approved")
        if db.execute("SELECT 1 FROM refunds WHERE charge=?",(row["charge"],)).fetchone():raise ValueError("Payment refunded")
        if db.execute("SELECT 1 FROM payment_refund_requests WHERE order_id=?",(order,)).fetchone():raise ValueError("Refund awaiting provider")
        if r=="owner" and role(row["admin_by"],db)!="admin":raise ValueError("Step 1: admin verification required first")
        if r=="admin":
            if row["admin_by"]==actor:return "pending",row["user_id"]
            audit(db,actor,"payment_verified",order,{"stars":row["stars"]})
            db.execute("UPDATE payment_review SET admin_by=?,owner_by=NULL WHERE order_id=?",(actor,order))
            return "pending",row["user_id"]
        db.execute("UPDATE payment_review SET owner_by=? WHERE order_id=?",(actor,order))
        approvals=db.execute("SELECT admin_by,owner_by FROM payment_review WHERE order_id=?",(order,)).fetchone()
        if not approvals[0] or not approvals[1] or approvals[0]==approvals[1]:return "pending",row["user_id"]
        # Both approvals, exact genuine receipt, and current license are required.
        sid=row["story_id"]
        items=db.execute("SELECT story_id FROM combo_order_items WHERE order_id=?",(order,)).fetchall()
        if sid.startswith("combo:"):
            if not items or not all(ready(db,x[0]) for x in items):raise ValueError("Combo unavailable")
        elif sid=="*":
            if not db.execute("SELECT 1 FROM stories WHERE licensed=1 AND (EXISTS(SELECT 1 FROM episodes e WHERE e.story_id=stories.id) OR EXISTS(SELECT 1 FROM video_assets v WHERE v.story_id=stories.id))").fetchone():raise ValueError("No eligible stories")
        elif not ready(db,sid):raise ValueError("Story unavailable")
        from media_passes import purchased
        sid=purchased(db,order,"stars",sid)
        duration=30 if row["days"]==-1 else row["days"]
        if duration not in DURATIONS:raise ValueError("Unsupported purchase duration")
        # Each purchase gets its full duration. An existing same-scope pass extends from its current expiry.
        previous=predecessors(db,row["user_id"],sid,now) if duration else []
        expiry=None if duration==0 else max([now]+[r[1] for r in previous])+duration*86400
        db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(?,?,?,?)",(row["user_id"],sid,expiry,row["charge"]))
        from rewards import reviewed_bonus
        reviewed_bonus(db,row["user_id"],sid,row["charge"])
        if duration:add(db,row["charge"],row["user_id"],sid,now,duration,previous)
        db.executemany("INSERT INTO combo_grant_items VALUES(?,?)",((row["charge"],x[0]) for x in items))
        db.execute("UPDATE orders SET paid=1 WHERE id=?",(order,))
        db.execute("UPDATE payment_review SET state='active',activated=? WHERE order_id=?",(now,order))
        audit(db,actor,"payment_activated",order,{"stars":row["stars"],"admin":row["admin_by"]})
        return "active",row["user_id"]
def refunded(db,charge,uid):
    with db:db.execute("UPDATE payment_review SET state='refunded' WHERE charge=? AND user_id=?",(charge,uid))

def request_refund(db,actor,order,reason,call):
    """Submit a genuine receipt once. A provider update can confirm an uncertain request."""
    from owner_controls import owner,audit
    from store import refund
    owner(actor)
    if os.getenv("STARS_REFUNDS_ENABLED")!="true":
        raise ValueError("Telegram refund requests are disabled")
    if not isinstance(order,str) or not isinstance(reason,str) or not 1<=len(reason.strip())<=200:
        raise ValueError("Choose an order and enter a refund reason")
    with db:
        db.execute("BEGIN IMMEDIATE")
        receipt=db.execute("""SELECT p.user_id,p.charge,p.state,r.order_id AS requested
                              FROM payment_review p LEFT JOIN payment_refund_requests r USING(order_id)
                              WHERE p.order_id=?""",(order,)).fetchone()
        if not receipt or receipt["user_id"]==actor or receipt["state"] not in ("held","pending","active","refunded"):
            raise ValueError("Eligible receipt required")
        if receipt["state"]=="refunded" or db.execute("SELECT 1 FROM refunds WHERE charge=?",(receipt["charge"],)).fetchone():
            return "refunded"
        if receipt["requested"]:
            return "awaiting_provider"
        db.execute("INSERT INTO payment_refund_requests VALUES(?,?,?,?)",(order,actor,reason.strip(),int(time.time())))
        audit(db,actor,"request_stars_refund",order,{"reason":reason.strip()})
    try:
        confirmed=call("refundStarPayment",user_id=receipt["user_id"],telegram_payment_charge_id=receipt["charge"])
    except (OSError,RuntimeError,ValueError):
        return "awaiting_provider"
    if confirmed is not True:
        return "awaiting_provider"
    refund(db,receipt["charge"],receipt["user_id"])
    return "refunded"

def reviewed_sales(db,now=None):
    now=int(time.time()) if now is None else now
    result=[]
    for days in (1,7,30):
        orders,gross,returned=db.execute("""SELECT COUNT(*),COALESCE(SUM(p.stars),0),
            COALESCE(SUM(CASE WHEN p.state='refunded' OR r.charge IS NOT NULL THEN p.stars ELSE 0 END),0)
            FROM payment_review p LEFT JOIN refunds r ON r.charge=p.charge AND r.user_id=p.user_id
            WHERE p.activated>=? AND p.activated<=?""",(now-days*86400,now)).fetchone()
        result.append({"days":days,"orders":orders,"stars_approved":gross,"stars_refunded":returned,
                       "stars_after_refunds":gross-returned})
    return result
def pending(db,actor):
    if not role(actor,db):raise ValueError("Staff only")
    return [dict(r) for r in db.execute("SELECT p.order_id,p.user_id,p.stars,p.admin_by,p.owner_by,p.received,o.story_id FROM payment_review p JOIN orders o ON o.id=p.order_id WHERE p.state='pending' ORDER BY received LIMIT 100")]

def hold(db,actor,order):
    """Reject activation, not the actual receipt. Refund reconciliation is still required."""
    from owner_controls import audit
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not role(actor,db):raise ValueError("Staff only")
        row=db.execute("SELECT user_id,state FROM payment_review WHERE order_id=?",(order,)).fetchone()
        if not row or row["state"]!="pending" or row["user_id"]==actor:raise ValueError("Order cannot be held")
        db.execute("UPDATE payment_review SET state='held' WHERE order_id=?",(order,))
        audit(db,actor,"payment_held",order,{})
        return row["user_id"]
def my_plan(db,uid,now=None):
    now=int(time.time()) if now is None else now
    rows=db.execute("""SELECT COALESCE(m.sid,g.story_id) story_id,
        COALESCE(s.title,g.story_id)||COALESCE(' · '||m.kind,'') title,g.expires
        FROM grants g LEFT JOIN media_scopes m ON m.scope=g.story_id
        LEFT JOIN stories s ON s.id=COALESCE(m.sid,g.story_id)
        WHERE g.user_id=? AND g.revoked=0 AND (g.expires IS NULL OR g.expires>?)
        ORDER BY title LIMIT 50""",(uid,now)).fetchall()
    pending=db.execute("SELECT COUNT(*) FROM payment_review WHERE user_id=? AND state='pending'",(uid,)).fetchone()[0]
    held=db.execute("SELECT COUNT(*) FROM payment_review WHERE user_id=? AND state='held'",(uid,)).fetchone()[0]
    return rows,pending,held
