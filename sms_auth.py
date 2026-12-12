"""First-party phone verification for an existing Telegram-linked account.
Twilio Verify is optional, billable, and disabled until configured.
"""
import base64,json,os,re,secrets,time,urllib.request,urllib.parse

def phone(value):
    if not isinstance(value,str) or not re.fullmatch(r"\+[1-9][0-9]{7,14}",value.strip()):
        raise ValueError("Use international E.164 phone number")
    return value.strip()
def init_sms(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS phone_links(phone TEXT PRIMARY KEY,user_id INTEGER UNIQUE NOT NULL);
    CREATE TABLE IF NOT EXISTS phone_challenges(id TEXT PRIMARY KEY,phone TEXT NOT NULL,user_id INTEGER NOT NULL,purpose TEXT NOT NULL,created INTEGER NOT NULL,expires INTEGER NOT NULL,tries INTEGER NOT NULL DEFAULT 0,used INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX IF NOT EXISTS phone_rate ON phone_challenges(phone,created);
    """)
def provider(path,fields):
    if path not in ("Verifications","VerificationCheck"): raise ValueError("Invalid operation")
    sid=os.environ["TWILIO_VERIFY_SERVICE_SID"]
    if not re.fullmatch(r"VA[0-9a-fA-F]{32}",sid): raise ValueError("Invalid service ID")
    auth=base64.b64encode((os.environ["TWILIO_ACCOUNT_SID"]+":"+os.environ["TWILIO_AUTH_TOKEN"]).encode()).decode()
    req=urllib.request.Request("https://verify.twilio.com/v2/Services/"+sid+"/"+path,data=urllib.parse.urlencode(fields).encode(),headers={"Authorization":"Basic "+auth,"Content-Type":"application/x-www-form-urlencoded"})
    from gateway import request
    with request(req,timeout=12) as r: return json.loads(r.read(100000))
def begin(db,number,purpose,user=None,now=None,send=None):
    number=phone(number);now=int(time.time()) if now is None else now
    if purpose not in ("link","login"): raise ValueError("Invalid purpose")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT user_id FROM phone_links WHERE phone=?",(number,)).fetchone()
        if purpose=="login":
            if not row:return None
            user=row[0]
        elif not user or row or db.execute("SELECT 1 FROM phone_links WHERE user_id=?",(user,)).fetchone(): return None
        if db.execute("SELECT COUNT(*) FROM phone_challenges WHERE created>? AND (phone=? OR user_id=?)",(now-3600,number,user)).fetchone()[0]>=3:return None
        if db.execute("SELECT COUNT(*) FROM phone_challenges WHERE created>?",(now-60,)).fetchone()[0]>=10:return None
        ident=secrets.token_urlsafe(24)
        db.execute("UPDATE phone_challenges SET used=1 WHERE phone=? AND used=0",(number,))
        db.execute("INSERT INTO phone_challenges VALUES(?,?,?,?,?,?,0,0)",(ident,number,user,purpose,now,now+600))
    try:
        result=(send or provider)("Verifications",{"To":number,"Channel":"sms"})
        if result.get("status")!="pending":raise ValueError("SMS not accepted")
    except Exception:
        with db:db.execute("UPDATE phone_challenges SET used=1 WHERE id=?",(ident,))
        raise
    return ident
def finish(db,ident,code,purpose,user=None,now=None,check=None):
    now=int(time.time()) if now is None else now
    if not isinstance(ident,str) or len(ident)>100 or not isinstance(code,str) or not re.fullmatch(r"[0-9]{4,10}",code):return None
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM phone_challenges WHERE id=? AND purpose=?",(ident,purpose)).fetchone()
        if not row or row["used"] or row["tries"]>=5 or row["expires"]<=now:return None
        if purpose=="link" and user!=row["user_id"]:return None
        db.execute("UPDATE phone_challenges SET tries=tries+1 WHERE id=?",(ident,))
        # Hold lock through verification to prevent concurrent use of same challenge.
        try: result=(check or provider)("VerificationCheck",{"To":row["phone"],"Code":code})
        except Exception: return None
        if result.get("status")!="approved":return None
        db.execute("UPDATE phone_challenges SET used=1 WHERE id=?",(ident,))
        if purpose=="link":
            if db.execute("SELECT 1 FROM phone_links WHERE phone=? OR user_id=?",(row["phone"],row["user_id"])).fetchone():return None
            db.execute("INSERT INTO phone_links VALUES(?,?)",(row["phone"],row["user_id"]))
        elif not db.execute("SELECT 1 FROM phone_links WHERE phone=? AND user_id=?",(row["phone"],row["user_id"])).fetchone():return None
        return row["user_id"]
