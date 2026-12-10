"""Noncash loyalty points and operator-issued access promotions.
No cash withdrawals, paid referrals, or third-party service benefits.
"""
import hashlib,secrets,time

def balance(db,user):
    return db.execute("""SELECT
      (SELECT COALESCE(SUM(points),0) FROM checkins WHERE user_id=?)+
      (SELECT COALESCE(SUM(r.points),0) FROM referral_credits r JOIN grants g ON g.charge=r.charge WHERE r.referrer=? AND g.revoked=0)-
      (SELECT COALESCE(SUM(points),0) FROM reward_spends WHERE user_id=?)""",(user,user,user)).fetchone()[0]

def available(db,story):
    from owner_controls import sale_open
    if not sale_open(db,story):return False
    return bool(db.execute("""SELECT 1 FROM stories s WHERE s.id=? AND s.licensed=1
       AND (EXISTS(SELECT 1 FROM visible_audio e WHERE e.story_id=s.id) OR EXISTS(SELECT 1 FROM visible_video v WHERE v.story_id=s.id))""",(story,)).fetchone())

def has_access(db,user,story,now):
    from store import allowed
    return allowed(db,user,story,now)

def redeem(db,user,story,now=None):
    now=int(time.time()) if now is None else now
    with db:
        db.execute("BEGIN IMMEDIATE")
        offer=db.execute("SELECT points,days FROM reward_offers WHERE story_id=? AND enabled=1",(story,)).fetchone()
        if not offer or not available(db,story): raise ValueError("Offer unavailable")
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
    now=int(time.time()) if now is None else now
    digest=promo_digest(code)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT story_id,days,max_uses FROM promo_codes WHERE digest=? AND enabled=1 AND expires>?",(digest,now)).fetchone()
        if not row or not available(db,row[0]): raise ValueError("Code unavailable")
        if db.execute("SELECT 1 FROM promo_claims WHERE digest=? AND user_id=?",(digest,user)).fetchone(): raise ValueError("Already claimed")
        if db.execute("SELECT COUNT(*) FROM promo_claims WHERE digest=?",(digest,)).fetchone()[0]>=row[2]: raise ValueError("Code unavailable")
        if has_access(db,user,row[0],now): raise ValueError("You already have access")
        db.execute("INSERT INTO promo_claims VALUES(?,?,?)",(digest,user,now))
        db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(?,?,?,?)",(user,row[0],now+row[1]*86400,"promo:"+digest+":"+str(user)))
        return row[0]
