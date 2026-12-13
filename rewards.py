"""Noncash loyalty points and operator-issued access promotions.
No cash withdrawals, paid referrals, or third-party service benefits.
"""
import hashlib,secrets,time

def balance(db,user):
    return db.execute("""SELECT
      (SELECT COALESCE(SUM(points),0) FROM checkins WHERE user_id=?)+
      (SELECT COALESCE(SUM(r.points),0) FROM referral_credits r JOIN grants g ON g.charge=r.charge WHERE r.referrer=? AND g.revoked=0)-
      (SELECT COALESCE(SUM(points),0) FROM reward_spends WHERE user_id=?)+
      (SELECT COALESCE(SUM(p.points),0) FROM loyalty_credits p JOIN grants g USING(charge)
        WHERE p.user_id=? AND g.revoked=0)""",(user,user,user,user)).fetchone()[0]

def available(db,story):
    from owner_controls import sale_open
    if not sale_open(db,story):return False
    return bool(db.execute("""SELECT 1 FROM stories s WHERE s.id=? AND s.licensed=1
       AND (EXISTS(SELECT 1 FROM visible_audio e WHERE e.story_id=s.id) OR EXISTS(SELECT 1 FROM visible_video v WHERE v.story_id=s.id))""",(story,)).fetchone())

def available_to(db,user,story):
    from owner_controls import playback_open
    return available(db,story) and playback_open(db,user,story)

def has_access(db,user,story,now):
    from store import allowed
    return allowed(db,user,story,now)

def redeem(db,user,story,now=None):
    now=int(time.time()) if now is None else now
    with db:
        db.execute("BEGIN IMMEDIATE")
        offer=db.execute("SELECT points,days FROM reward_offers WHERE story_id=? AND enabled=1",(story,)).fetchone()
        if not offer or not available_to(db,user,story): raise ValueError("Offer unavailable")
        if has_access(db,user,story,now): raise ValueError("You already have access")
        if balance(db,user)<offer[0]: raise ValueError("Not enough points")
        ident="reward:"+secrets.token_hex(24)
        db.execute("INSERT INTO reward_spends VALUES(?,?,?,?,?)",(ident,user,story,offer[0],now))
        db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(?,?,?,?)",(user,story,now+offer[1]*86400,ident))
        return balance(db,user)

def promo_digest(code):
    if not isinstance(code,str) or not 16<=len(code)<=128 or not code.isascii(): raise ValueError("Invalid code")
    return hashlib.sha256(code.encode()).hexdigest()

def claim_promo(db,user,code,now=None):
    from telegram_panels import enabled
    if not enabled(db,"promotions"):raise ValueError("Promotions disabled")
    now=int(time.time()) if now is None else now
    digest=promo_digest(code)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT story_id,days,max_uses FROM promo_codes WHERE digest=? AND enabled=1 AND expires>?",(digest,now)).fetchone()
        if not row or not available_to(db,user,row[0]): raise ValueError("Code unavailable")
        if db.execute("SELECT 1 FROM promo_claims WHERE digest=? AND user_id=?",(digest,user)).fetchone(): raise ValueError("Already claimed")
        if db.execute("SELECT COUNT(*) FROM promo_claims WHERE digest=?",(digest,)).fetchone()[0]>=row[2]: raise ValueError("Code unavailable")
        if has_access(db,user,row[0],now): raise ValueError("You already have access")
        db.execute("INSERT INTO promo_claims VALUES(?,?,?)",(digest,user,now))
        db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(?,?,?,?)",(user,row[0],now+row[1]*86400,"promo:"+digest+":"+str(user)))
        return row[0]


def init_promotions(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS loyalty_credits(charge TEXT PRIMARY KEY REFERENCES grants(charge),
        user_id INTEGER,reason TEXT,points INTEGER NOT NULL CHECK(points BETWEEN 1 AND 10000));
    CREATE UNIQUE INDEX IF NOT EXISTS first_credit ON loyalty_credits(user_id) WHERE reason='first';
    CREATE TABLE IF NOT EXISTS trial_offers(story_id TEXT PRIMARY KEY REFERENCES stories(id),
        days INTEGER NOT NULL CHECK(days BETWEEN 1 AND 7));
    CREATE TABLE IF NOT EXISTS trial_claims(user_id INTEGER,story_id TEXT REFERENCES stories(id),
        created INTEGER NOT NULL,PRIMARY KEY(user_id,story_id));
    CREATE TABLE IF NOT EXISTS gift_codes(id TEXT PRIMARY KEY,digest TEXT UNIQUE REFERENCES promo_codes(digest));
    """)


def eligible_trials(db,uid):
    import os
    from telegram_panels import enabled
    if os.getenv("TRIALS_ENABLED")!="true" or not enabled(db,"promotions"):return {}
    return dict(db.execute("""SELECT t.story_id,t.days FROM trial_offers t
        LEFT JOIN story_controls c USING(story_id)
        WHERE COALESCE(c.sales,1)=1 AND COALESCE(c.playback,1)=1 AND COALESCE(c.archived,0)=0
        AND NOT EXISTS(SELECT 1 FROM trial_claims x WHERE x.story_id=t.story_id AND x.user_id=?)
        AND NOT EXISTS(SELECT 1 FROM story_user_blocks b WHERE b.story_id=t.story_id AND b.user_id=?)""",(uid,uid)))


def claim_trial(db,uid,sid):
    if not isinstance(sid,str):raise ValueError("Invalid trial")
    with db:
        db.execute("BEGIN IMMEDIATE")
        now=int(time.time())
        days=eligible_trials(db,uid).get(sid)
        if not days or not available(db,sid) or has_access(db,uid,sid,now):
            raise ValueError("Trial unavailable")
        db.execute("INSERT INTO trial_claims VALUES(?,?,?)",(uid,sid,now))
        db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(?,?,?,?)",
                   (uid,sid,now+days*86400,"trial:"+secrets.token_hex(24)))
        return {"days":days}


def manage_promotion(db,actor,data):
    import os
    from owner_controls import owner,audit
    owner(actor)
    sid,op,days=data.get("story"),data.get("operation"),data.get("days")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if op=="cancel_gift":
            key=data.get("id")
            if not isinstance(key,str) or not db.execute("""UPDATE promo_codes SET enabled=0
                WHERE digest=(SELECT digest FROM gift_codes WHERE id=?) AND enabled=1
                AND NOT EXISTS(SELECT 1 FROM promo_claims WHERE digest=promo_codes.digest)""",(key,)).rowcount:
                raise ValueError("Gift unavailable")
            audit(db,actor,"gift_cancelled",key,{})
            return {"ok":True}
        if not isinstance(sid,str) or type(days)!=int:raise ValueError("Invalid offer")
        if op=="trial" and 0<=days<=7:
            if days:
                if os.getenv("TRIALS_ENABLED")!="true" or not available(db,sid):raise ValueError("Trial unavailable")
                db.execute("INSERT OR REPLACE INTO trial_offers VALUES(?,?)",(sid,days))
            else:db.execute("DELETE FROM trial_offers WHERE story_id=?",(sid,))
            audit(db,actor,"trial_offer",sid,{"days":days})
            return {"ok":True}
        if op=="gift" and 1<=days<=365 and os.getenv("PROMOS_ENABLED")=="true" and available(db,sid):
            code=secrets.token_urlsafe(24)
            key=secrets.token_hex(8)
            expires=int(time.time())+7*86400
            db.execute("INSERT INTO promo_codes VALUES(?,?,?,?,1,1)",(promo_digest(code),sid,days,expires))
            db.execute("INSERT INTO gift_codes VALUES(?,?)",(key,promo_digest(code)))
            audit(db,actor,"gift_created",sid,{"id":key,"days":days})
            return {"id":key,"code":code}
        raise ValueError("Check server flags, story and duration")

def reviewed_bonus(db,user,scope,charge):
    """Only called within the second-review transaction. No cash or access is granted here."""
    previous=db.execute("""SELECT count(*),coalesce(sum(g.story_id=? AND g.revoked=0),0)
        FROM grants g JOIN payment_review p USING(charge) WHERE g.user_id=? AND g.charge<>?
        AND p.activated IS NOT NULL""",(scope,user,charge)).fetchone()
    if previous[0] and not previous[1]:return
    kind="renewal" if previous[0] else "first"
    setting=db.execute("SELECT value FROM owner_settings WHERE key=?",("bonus:"+kind,)).fetchone()
    if setting and setting[0].isdigit() and 1<=int(setting[0])<=10000:
        db.execute("INSERT OR IGNORE INTO loyalty_credits VALUES(?,?,?,?)",(charge,user,kind,int(setting[0])))
