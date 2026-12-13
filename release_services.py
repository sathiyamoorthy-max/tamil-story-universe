"""Mini App checkout, customer support and owner action inbox. No client-side grant."""
from business_controls import duration as term_days
import os,time,uuid,re
from urllib.parse import urlsplit
import payment_review as review
from owner_controls import payments_open
def init_release(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS free_previews(story_id TEXT REFERENCES stories(id),kind TEXT NOT NULL CHECK(kind IN ('audio','video')),number INTEGER NOT NULL,PRIMARY KEY(story_id,kind));
    CREATE TABLE IF NOT EXISTS miniapp_invoices(order_id TEXT PRIMARY KEY REFERENCES orders(id),created INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS support_tickets(id TEXT PRIMARY KEY,user_id INTEGER NOT NULL,topic TEXT NOT NULL,message TEXT NOT NULL,created INTEGER NOT NULL,state TEXT NOT NULL DEFAULT 'open',reply TEXT NOT NULL DEFAULT '',updated INTEGER NOT NULL);
    """)
def invoice(db,uid,sid,plan,stars,call,now=None):
    now=int(time.time()) if now is None else now
    if not payments_open(db,os.getenv("LIVE_PAYMENTS_ENABLED","false").lower()=="true"):raise ValueError("New payments are disabled")
    if type(stars)!=int or stars<1 or not isinstance(sid,str) or not isinstance(plan,str):raise ValueError("Invalid package")
    if db.execute("""SELECT 1 FROM orders o JOIN miniapp_invoices i ON i.order_id=o.id LEFT JOIN payment_review p ON p.order_id=o.id WHERE o.user_id=? AND o.story_id=? AND o.paid=0 AND p.order_id IS NULL AND i.created>?""",(uid,sid,now-900)).fetchone():raise ValueError("An invoice was recently opened. Wait or check My payments before paying again.")
    order,amount,days=review.create(db,uid,sid,plan,expected_stars=stars)
    title=db.execute("SELECT title FROM stories WHERE id=?",(sid,)).fetchone()[0]
    if "-" in plan:title=plan.split("-")[0]+" · "+title
    return issue_invoice(db,order,amount,days,title,call,now)
def issue_invoice(db,order,amount,days,title,call,now):
    with db:db.execute("INSERT INTO miniapp_invoices VALUES(?,?)",(order,now))
    link=call("createInvoiceLink",title=title[:32],description=("Lifetime" if days==0 else str(days)+" days")+"; access after independent admin and owner approval",payload=order,provider_token="",currency="XTR",prices=[{"label":"Story access","amount":amount}])
    u=urlsplit(link if isinstance(link,str) else "")
    if u.scheme!="https" or u.netloc!="t.me" or not (u.path.startswith("/$") or u.path.startswith("/invoice/")):raise ValueError("Unexpected invoice URL")
    return {"order_id":order,"url":link,"stars":amount,"days":days}
def public_offers(db,uid):
    from business_controls import offers,PLANS
    from owner_controls import sale_open,playback_open
    out=[]
    for kind in ("all","combo"):
        for key,o in offers(db,kind).items():
            if not o["enabled"]:continue
            ids=o["stories"] if kind=="combo" else [x[0] for x in db.execute("SELECT id FROM stories WHERE licensed=1")]
            eligible=[sid for sid in ids if review.ready(db,sid) and sale_open(db,sid) and playback_open(db,uid,sid)]
            if not eligible or (kind=="combo" and len(eligible)!=len(ids)):continue
            out.append({"kind":kind,"key":key,"plan":o["plan"],"stars":o["stars"],"days":term_days(db,o["plan"]),"title":"All Stories" if kind=="all" else key,"story_titles":[db.execute("SELECT title FROM stories WHERE id=?",(sid,)).fetchone()[0] for sid in eligible] if kind=="combo" else []})
    return out
def global_invoice(db,uid,kind,key,stars,call,now=None):
    from business_controls import offers,PLANS
    from combos import create_order
    import hashlib
    now=int(time.time()) if now is None else now
    if not payments_open(db,os.getenv("LIVE_PAYMENTS_ENABLED","false").lower()=="true") or not review.configured(db):raise ValueError("New payments unavailable")
    if kind not in ("all","combo") or not isinstance(key,str) or type(stars)!=int:raise ValueError("Invalid offer")
    current=next((o for o in public_offers(db,uid) if o["kind"]==kind and o["key"]==key),None)
    if not current or current["stars"]!=stars:raise ValueError("Offer changed or unavailable")
    offer=offers(db,kind)[key]
    scope="*" if kind=="all" else "combo:"+key+":"+hashlib.sha256("\0".join(sorted(offer["stories"])).encode()).hexdigest()[:24]
    if db.execute("SELECT 1 FROM grants WHERE user_id=? AND story_id IN (?, '*') AND revoked=0 AND expires IS NULL",(uid,scope)).fetchone():raise ValueError("You already own lifetime access")
    if db.execute("""SELECT 1 FROM orders o LEFT JOIN payment_review p ON p.order_id=o.id LEFT JOIN checkout_claims c ON c.order_id=o.id LEFT JOIN miniapp_invoices i ON i.order_id=o.id WHERE o.user_id=? AND o.story_id=? AND o.paid=0 AND (p.state IN ('pending','held') OR (p.order_id IS NULL AND (c.order_id IS NOT NULL OR i.created>?)))""",(uid,scope,now-900)).fetchone():raise ValueError("Existing payment needs confirmation")
    days=term_days(db,offer["plan"])
    if kind=="combo":order,amount,_=create_order(db,uid,key,offer,30)
    else:
        order=uuid.uuid4().hex;amount=stars
        with db:db.execute("INSERT INTO orders VALUES(?,?,?,?,?,0)",(order,uid,scope,amount,days))
    return issue_invoice(db,order,amount,days,current["title"],call,now)
def invoice_fresh(db,order,now=None):
    now=int(time.time()) if now is None else now
    row=db.execute("SELECT created FROM miniapp_invoices WHERE order_id=?",(order,)).fetchone()
    return not row or now<row[0]+900
TOPICS=("payment","access","audio","video","other")
def ticket(db,uid,topic,message,now=None):
    now=int(time.time()) if now is None else now
    if topic not in TOPICS or not isinstance(message,str) or not 5<=len(message.strip())<=1000:raise ValueError("Choose topic and enter 5–1000 characters")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT COUNT(*) FROM support_tickets WHERE user_id=? AND state='open'",(uid,)).fetchone()[0]>=5:raise ValueError("You already have five open requests")
        ident=uuid.uuid4().hex
        db.execute("INSERT INTO support_tickets(id,user_id,topic,message,created,updated) VALUES(?,?,?,?,?,?)",(ident,uid,topic,message.strip(),now,now))
    return ident
def my_tickets(db,uid):
    return [dict(r) for r in db.execute("SELECT id,topic,message,state,reply,created,updated FROM support_tickets WHERE user_id=? ORDER BY updated DESC LIMIT 50",(uid,))]
def inbox(db,actor):
    from owner_controls import owner
    owner(actor)
    from payment_review import reviewed_sales
    import time
    now=int(time.time())
    expiring=db.execute("""SELECT COUNT(*) FROM (
        SELECT user_id,story_id FROM grants WHERE revoked=0
        GROUP BY user_id,story_id HAVING COUNT(*)=COUNT(expires)
        AND MAX(expires)>? AND MAX(expires)<=?)""",(now,now+7*86400)).fetchone()[0]
    overdue=db.execute("SELECT COUNT(*) FROM payment_review WHERE state='pending' AND received<=?",(now-86400,)).fetchone()[0]
    missing=db.execute("""SELECT s.id,s.title,COUNT(*) missing,MIN(e.number) first
        FROM expected_episodes e JOIN stories s ON s.id=e.story_id
        LEFT JOIN episodes a ON a.story_id=e.story_id AND a.number=e.number
        WHERE a.number IS NULL GROUP BY s.id ORDER BY missing DESC,s.title LIMIT 50""")
    uncertain=db.execute("""SELECT d.sid,s.title,d.kind,d.episode,d.started,d.state
        FROM deliveries d JOIN stories s ON s.id=d.sid
        WHERE d.state='uncertain' OR (d.state='sent' AND d.started<=?)
        ORDER BY d.started LIMIT 50""",(now-1800,))
    return {"missing":[dict(r) for r in missing],"deliveries":[dict(r) for r in uncertain],
            "upi":db.execute("SELECT COUNT(*) FROM web_orders WHERE state IN ('submitted','bank_checked','held','needs_proof')").fetchone()[0],
            "web":db.execute("SELECT COUNT(*) FROM web_orders WHERE state IN ('pending','verified','refund_review','creating','open')").fetchone()[0],
            "prices":db.execute("SELECT COUNT(*) FROM price_proposals").fetchone()[0],
            "sales":reviewed_sales(db,now),"expiring_scopes":expiring,"overdue":overdue,
            "payments":db.execute("SELECT COUNT(*) FROM payment_review WHERE state='pending'").fetchone()[0],"held_payments":db.execute("SELECT COUNT(*) FROM payment_review WHERE state='held'").fetchone()[0],"imports":db.execute("SELECT COUNT(*) FROM telegram_inbox WHERE state IN ('review','copying')").fetchone()[0],"tickets":[dict(r) for r in db.execute("SELECT id,user_id,topic,message,created FROM support_tickets WHERE state='open' ORDER BY created LIMIT 100")]}
def answer(db,actor,ident,reply):
    from owner_controls import owner,audit
    owner(actor)
    if not isinstance(ident,str) or not isinstance(reply,str) or not 1<=len(reply.strip())<=1000:raise ValueError("Enter a valid reply")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("UPDATE support_tickets SET reply=?,state='answered',updated=? WHERE id=? AND state='open'",(reply.strip(),int(time.time()),ident)).rowcount:raise ValueError("Open ticket not found")
        audit(db,actor,"support_reply",ident,{"answered":True})

def set_preview(db,actor,sid,kind,number,enabled):
    from owner_controls import owner,audit
    owner(actor)
    if kind not in ("audio","video") or type(number)!=int or not 1<=number<=1000000 or type(enabled)!=bool:raise ValueError("Invalid preview")
    table="visible_audio" if kind=="audio" else "visible_video"
    with db:
        db.execute("BEGIN IMMEDIATE")
        if enabled:
            if not db.execute("SELECT 1 FROM stories s JOIN "+table+" e ON e.story_id=s.id WHERE s.id=? AND s.licensed=1 AND e.number=?",(sid,number)).fetchone():raise ValueError("Licensed visible episode required")
            db.execute("INSERT INTO free_previews VALUES(?,?,?) ON CONFLICT(story_id,kind) DO UPDATE SET number=excluded.number",(sid,kind,number))
        else:db.execute("DELETE FROM free_previews WHERE story_id=? AND kind=? AND number=?",(sid,kind,number))
        audit(db,actor,"free_preview",sid,{"kind":kind,"episode":number,"enabled":enabled})
def preview_allowed(db,uid,sid,kind,number):
    from media_passes import early
    if early(db,sid,kind,number):return False
    from owner_controls import row,playback_open
    if kind not in ("audio","video") or type(number)!=int:return False
    if row(db,sid)["archived"] or not playback_open(db,uid,sid):return False
    table="visible_audio" if kind=="audio" else "visible_video"
    return bool(db.execute("SELECT 1 FROM free_previews p JOIN stories s ON s.id=p.story_id JOIN "+table+" e ON e.story_id=p.story_id AND e.number=p.number WHERE p.story_id=? AND p.kind=? AND p.number=? AND s.licensed=1",(sid,kind,number)).fetchone())
def preview_list(db,sid,uid=None):
    rows=[dict(r) for r in db.execute("SELECT kind,number FROM free_previews WHERE story_id=?",(sid,))]
    return rows if uid is None else [r for r in rows if preview_allowed(db,uid,sid,r["kind"],r["number"])]
