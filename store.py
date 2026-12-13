"""Persistent store and entitlement rules. SQLite WAL, UTC timestamps."""
import sqlite3, time, json, hashlib
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from features import month_end

def connect(path):
    db=sqlite3.connect(path,timeout=15)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db

def init(db):
    db.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS media_alerts(id INTEGER PRIMARY KEY CHECK(id=1),state TEXT NOT NULL,sent INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS stories(id TEXT PRIMARY KEY,title TEXT NOT NULL,kind TEXT NOT NULL,plan TEXT NOT NULL,price INTEGER NOT NULL,licensed INTEGER NOT NULL DEFAULT 0,author TEXT,studio TEXT,genre TEXT);
    CREATE TABLE IF NOT EXISTS episodes(story_id TEXT REFERENCES stories(id),number INTEGER CHECK(number>0),digest TEXT UNIQUE NOT NULL,path TEXT NOT NULL,PRIMARY KEY(story_id,number));
    CREATE TABLE IF NOT EXISTS grants(user_id INTEGER,story_id TEXT,expires INTEGER,charge TEXT UNIQUE NOT NULL,revoked INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,user_id INTEGER,story_id TEXT,stars INTEGER,days INTEGER,paid INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS checkins(user_id INTEGER,day TEXT,points INTEGER,PRIMARY KEY(user_id,day));
    CREATE TABLE IF NOT EXISTS referrals(invited_user INTEGER PRIMARY KEY,referrer INTEGER NOT NULL CHECK(invited_user<>referrer));
    CREATE TABLE IF NOT EXISTS refunds(charge TEXT PRIMARY KEY,user_id INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS favourites(user_id INTEGER,story_id TEXT REFERENCES stories(id),PRIMARY KEY(user_id,story_id));
    CREATE TABLE IF NOT EXISTS progress(user_id INTEGER,story_id TEXT,episode INTEGER,seconds INTEGER,updated INTEGER,PRIMARY KEY(user_id,story_id,episode),FOREIGN KEY(story_id,episode) REFERENCES episodes(story_id,number));
    CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY,user_id INTEGER,title TEXT,created INTEGER,status TEXT DEFAULT 'open',UNIQUE(user_id,title));
    CREATE TABLE IF NOT EXISTS expected_episodes(story_id TEXT REFERENCES stories(id),number INTEGER CHECK(number>0),PRIMARY KEY(story_id,number));
    CREATE TABLE IF NOT EXISTS audio_fingerprints(digest TEXT PRIMARY KEY,story_id TEXT,number INTEGER,UNIQUE(story_id,number));
    CREATE TABLE IF NOT EXISTS login_sessions(user_id INTEGER PRIMARY KEY,session_id TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS episode_notices(user_id INTEGER,story_id TEXT,number INTEGER,PRIMARY KEY(user_id,story_id,number));
    CREATE TABLE IF NOT EXISTS notification_preferences(user_id INTEGER PRIMARY KEY,enabled INTEGER NOT NULL,since INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS episode_events(story_id TEXT,number INTEGER,created INTEGER,PRIMARY KEY(story_id,number));
    CREATE TABLE IF NOT EXISTS reward_offers(story_id TEXT PRIMARY KEY REFERENCES stories(id),points INTEGER NOT NULL CHECK(points>0),days INTEGER NOT NULL CHECK(days BETWEEN 1 AND 365),enabled INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS reward_spends(id TEXT PRIMARY KEY,user_id INTEGER,story_id TEXT,points INTEGER NOT NULL CHECK(points>0),created INTEGER);
    CREATE TABLE IF NOT EXISTS promo_codes(digest TEXT PRIMARY KEY,story_id TEXT REFERENCES stories(id),days INTEGER NOT NULL CHECK(days BETWEEN 1 AND 365),expires INTEGER NOT NULL,max_uses INTEGER NOT NULL CHECK(max_uses>0),enabled INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS promo_claims(digest TEXT,user_id INTEGER,created INTEGER,PRIMARY KEY(digest,user_id));
    CREATE TABLE IF NOT EXISTS combo_order_items(order_id TEXT REFERENCES orders(id),story_id TEXT REFERENCES stories(id),PRIMARY KEY(order_id,story_id));
    CREATE TABLE IF NOT EXISTS combo_grant_items(charge TEXT REFERENCES grants(charge),story_id TEXT REFERENCES stories(id),PRIMARY KEY(charge,story_id));
    CREATE TABLE IF NOT EXISTS referral_credits(invited_user INTEGER PRIMARY KEY REFERENCES referrals(invited_user),referrer INTEGER NOT NULL,charge TEXT UNIQUE NOT NULL REFERENCES grants(charge),points INTEGER NOT NULL CHECK(points BETWEEN 1 AND 10000),created INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS idx_grants_user ON grants(user_id,story_id,revoked,expires);
    CREATE INDEX IF NOT EXISTS idx_combo_story ON combo_grant_items(story_id,charge);
    """)
    for s in json.loads(Path(__file__).with_name("catalogue.json").read_text())["stories"]:
        sid=hashlib.sha256(s["title"].casefold().encode()).hexdigest()[:20]
        db.execute("INSERT OR IGNORE INTO stories(id,title,kind,plan,price) VALUES(?,?,?,?,?)",(sid,s["title"],s["type"],s["plan"],s["price"]))
    from rewards import init_promotions
    init_promotions(db)
    from email_auth import init_email
    init_email(db)
    from sms_auth import init_sms
    init_sms(db)
    from subscriber_channel import init_members
    init_members(db)
    from recurring import init_recurring
    init_recurring(db)
    from telegram_vault import init_vault
    init_vault(db)
    import campaigns
    campaigns.init(db)
    import webshop
    webshop.init(db)
    import manual_upi
    manual_upi.init(db)
    from chat_library import init_chat
    init_chat(db)
    from renewal_ledger import init_ledger
    init_ledger(db)
    from payment_review import init_review
    init_review(db)
    from video_library import init_video
    init_video(db)
    from owner_controls import init_controls
    init_controls(db)
    from media_controls import init_media
    init_media(db)
    from customer_experience import init_customer
    init_customer(db)
    import dealers, media_passes, upstream_watch, cover_art
    cover_art.init(db)
    dealers.init(db)
    import channel_sync
    channel_sync.init(db)
    media_passes.init(db)
    upstream_watch.init(db)
    from release_services import init_release
    init_release(db)
    from local_assistant import init_ai
    init_ai(db)
    db.commit()

ENTITLED_STORIES = """
    FROM stories s JOIN grants g ON (g.story_id=s.id OR EXISTS(
        SELECT 1 FROM media_scopes m WHERE m.scope=g.story_id AND m.sid=s.id) OR g.story_id='*' OR EXISTS(
        SELECT 1 FROM combo_grant_items i WHERE i.charge=g.charge AND i.story_id=s.id))
    LEFT JOIN story_controls c ON c.story_id=s.id
    WHERE g.user_id=? AND g.revoked=0 AND (g.expires IS NULL OR g.expires>?)
      AND s.licensed=1 AND COALESCE(c.playback,1)=1
      AND NOT EXISTS(SELECT 1 FROM story_user_blocks b WHERE b.story_id=s.id AND b.user_id=g.user_id)
"""

def allowed(db,user,story,now=None):
    now=int(time.time()) if now is None else now
    return bool(db.execute("SELECT 1 "+ENTITLED_STORIES+" AND s.id=? LIMIT 1",(user,now,story)).fetchone())

def access_expiries(db,user,now=None):
    now=int(time.time()) if now is None else now
    return dict(db.execute("""
        SELECT s.id,CASE WHEN COUNT(*)=COUNT(g.expires) THEN MAX(g.expires) END
        """+ENTITLED_STORIES+" GROUP BY s.id",(user,now)))

def entitled_story_ids(db,user,now=None):
    now=int(time.time()) if now is None else now
    return {row[0] for row in db.execute("SELECT DISTINCT s.id "+ENTITLED_STORIES,(user,now))}

def settle(db,order,user,stars,charge,now=None):
    now=int(time.time()) if now is None else now
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM orders WHERE id=? AND user_id=? AND stars=?",(order,user,stars)).fetchone()
        if not row or db.execute("SELECT 1 FROM media_quotes WHERE order_id=? AND channel='stars'",(order,)).fetchone(): return False
        if db.execute("SELECT 1 FROM refunds WHERE charge=?",(charge,)).fetchone(): return False
        if row["paid"]:
            return bool(db.execute("SELECT 1 FROM grants WHERE charge=? AND user_id=? AND story_id=?",(charge,user,row["story_id"])).fetchone())
        if db.execute("SELECT 1 FROM grants WHERE charge=?",(charge,)).fetchone(): return False
        items=db.execute("SELECT story_id FROM combo_order_items WHERE order_id=?",(order,)).fetchall()
        if row["story_id"].startswith("combo:") and not items: return False
        expiry=None
        if row["days"] == -1:
            expiry=month_end(now)
        elif row["days"] > 0:
            prev=db.execute("SELECT MAX(expires) FROM grants WHERE user_id=? AND story_id=? AND revoked=0",(user,row["story_id"])).fetchone()[0]
            expiry=max(now,prev or now)+row["days"]*86400
        db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(?,?,?,?)",(user,row["story_id"],expiry,charge))
        db.executemany("INSERT INTO combo_grant_items VALUES(?,?)",((charge,i[0]) for i in items))
        db.execute("UPDATE orders SET paid=1 WHERE id=?",(order,))
        return True

def refund(db,charge,user):
    """Record provider refund even if its receipt arrived before the payment."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        existing=db.execute("SELECT user_id,story_id FROM grants WHERE charge=?",(charge,)).fetchone()
        if existing and existing[0]!=user:return
        db.execute("INSERT OR IGNORE INTO refunds VALUES(?,?)",(charge,user))
        db.execute("UPDATE grants SET revoked=1 WHERE charge=? AND user_id=?",(charge,user))
        db.execute("UPDATE payment_review SET state='refunded' WHERE charge=? AND user_id=?",(charge,user))
        if existing:
            from renewal_ledger import reconcile
            reconcile(db,user,existing[1])

def claim_daily(db,user,day):
    from telegram_panels import enabled
    if not enabled(db,"daily"):
        from rewards import balance
        return balance(db,user)
    with db:
        db.execute("INSERT OR IGNORE INTO checkins VALUES(?,?,?)",(user,day,5))
        from rewards import balance
        return balance(db,user)
