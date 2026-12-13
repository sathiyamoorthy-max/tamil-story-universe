"""First-party email OTP for existing Telegram-linked accounts only."""
import hashlib,hmac,re,secrets,time,smtplib,ssl
from email.message import EmailMessage

def address(value):
    if not isinstance(value,str): raise ValueError("Invalid email")
    v=value.strip().lower()
    if len(v)>254 or not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[a-z0-9-]+(?:\.[a-z0-9-]+)+",v):
        raise ValueError("Invalid email")
    return v

def init_email(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS email_links(email TEXT PRIMARY KEY,user_id INTEGER UNIQUE NOT NULL);
    CREATE TABLE IF NOT EXISTS email_challenges(id TEXT PRIMARY KEY,email TEXT NOT NULL,user_id INTEGER NOT NULL,purpose TEXT NOT NULL,digest TEXT NOT NULL,created INTEGER NOT NULL,expires INTEGER NOT NULL,tries INTEGER NOT NULL DEFAULT 0,used INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX IF NOT EXISTS email_challenge_rate ON email_challenges(email,created);
    """)
def digest(key,ident,code):
    if len(key)<32: raise ValueError("Email key missing")
    return hmac.new(key.encode(),(ident+":"+code).encode(),hashlib.sha256).hexdigest()
def start(db,email,purpose,key,user=None,now=None):
    email=address(email);now=int(time.time()) if now is None else now
    if purpose not in ("login","link","register"): raise ValueError("Invalid purpose")
    with db:
        db.execute("BEGIN IMMEDIATE")
        linked=db.execute("SELECT user_id FROM email_links WHERE email=?",(email,)).fetchone()
        if purpose=="register":
            if linked:return None,None
            # Telegram IDs fit in 52 bits. Reserve the next safe JS integer range.
            user=2**52+secrets.randbelow(2**52)
        elif purpose=="login":
            if not linked: return None,None
            user=linked[0]
        else:
            if not user or linked or db.execute("SELECT 1 FROM email_links WHERE user_id=?",(user,)).fetchone(): return None,None
        if db.execute("SELECT COUNT(*) FROM email_challenges WHERE created>? AND (email=? OR user_id=?)",(now-3600,email,user)).fetchone()[0]>=3: return None,None
        if db.execute("SELECT COUNT(*) FROM email_challenges WHERE created>?",(now-60,)).fetchone()[0]>=20: return None,None
        ident=secrets.token_urlsafe(24);code=f"{secrets.randbelow(1000000):06d}"
        db.execute("INSERT INTO email_challenges VALUES(?,?,?,?,?,?,?,0,0)",(ident,email,user,purpose,digest(key,ident,code),now,now+600))
        return ident,code

def finish(db,ident,code,purpose,key,user=None,now=None):
    now=int(time.time()) if now is None else now
    if not isinstance(ident,str) or len(ident)>100 or not isinstance(code,str) or not re.fullmatch(r"[0-9]{6}",code): return None
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM email_challenges WHERE id=? AND purpose=?",(ident,purpose)).fetchone()
        if not row or row["used"] or row["tries"]>=5 or row["expires"]<=now: return None
        if purpose=="link" and user!=row["user_id"]: return None
        db.execute("UPDATE email_challenges SET tries=tries+1 WHERE id=?",(ident,))
        if not hmac.compare_digest(row["digest"],digest(key,ident,code)): return None
        db.execute("UPDATE email_challenges SET used=1 WHERE id=?",(ident,))
        if purpose in ("link","register"):
            if db.execute("SELECT 1 FROM email_links WHERE email=? OR user_id=?",(row["email"],row["user_id"])).fetchone(): return None
            db.execute("INSERT INTO email_links VALUES(?,?)",(row["email"],row["user_id"]))
        elif not db.execute("SELECT 1 FROM email_links WHERE email=? AND user_id=?",(row["email"],row["user_id"])).fetchone(): return None
        return row["user_id"]

def send_code(env,email,code):
    msg=EmailMessage()
    msg["From"]=env["SMTP_FROM"];msg["To"]=address(email)
    msg["Subject"]="Tamil Story Universe verification"
    msg.set_content("Your Tamil Story Universe code is "+code+". It expires in 10 minutes. Never share this code.")
    with smtplib.SMTP_SSL(env["SMTP_HOST"],int(env.get("SMTP_PORT","465")),context=ssl.create_default_context(),timeout=12) as smtp:
        smtp.login(env["SMTP_USERNAME"],env["SMTP_PASSWORD"])
        smtp.send_message(msg)
