"""Optional dedicated subscriber announcement channel and opt-in renewal reminders.
The channel must contain announcements only, not protected media.
"""
import gateway
import hashlib,os,time,json,urllib.request,logging
LOG=logging.getLogger(__name__)

def init_members(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS channel_invites(link_hash TEXT PRIMARY KEY,user_id INTEGER,chat_id TEXT,expires INTEGER);
    CREATE TABLE IF NOT EXISTS channel_members(chat_id TEXT,user_id INTEGER,state TEXT,PRIMARY KEY(chat_id,user_id));
    CREATE TABLE IF NOT EXISTS renewal_preferences(user_id INTEGER PRIMARY KEY,enabled INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS renewal_notices(user_id INTEGER,scope TEXT,expiry INTEGER,PRIMARY KEY(user_id,scope,expiry));
    """)
def all_access(db,uid,now=None):
    now=int(time.time()) if now is None else now
    return bool(db.execute("SELECT 1 FROM grants WHERE user_id=? AND story_id='*' AND revoked=0 AND (expires IS NULL OR expires>?)",(uid,now)).fetchone())
def channel_id():
    if os.getenv("SUBSCRIBER_CHANNEL_ENABLED","false")!="true":return None
    chat=os.getenv("SUBSCRIBER_CHANNEL_ID","")
    return chat if chat.startswith("-100") and chat[1:].isdigit() else None
def fingerprint(link):
    return hashlib.sha256(link.encode()).hexdigest()
def invite(db,uid,call,now=None):
    chat=channel_id();now=int(time.time()) if now is None else now
    if not chat or not all_access(db,uid,now):return None
    if db.execute("SELECT 1 FROM channel_members WHERE chat_id=? AND user_id=? AND state='revoked'",(chat,uid)).fetchone():
        call("unbanChatMember",chat_id=chat,user_id=uid,only_if_banned=True)
    data=call("createChatInviteLink",chat_id=chat,expire_date=now+600,creates_join_request=True,name="Story Universe subscriber")
    link=data["invite_link"]
    with db:db.execute("INSERT INTO channel_invites VALUES(?,?,?,?)",(fingerprint(link),uid,chat,now+600))
    return link
def join(db,q,call,now=None):
    chat=channel_id();now=int(time.time()) if now is None else now
    if not chat or str(q.get("chat",{}).get("id"))!=chat:return False
    link=q.get("invite_link",{}).get("invite_link");uid=q["from"]["id"]
    if not link:return False
    row=db.execute("SELECT * FROM channel_invites WHERE link_hash=? AND chat_id=?",(fingerprint(link),chat)).fetchone()
    if not row:return False
    if row["user_id"]!=uid or row["expires"]<=now or not all_access(db,uid,now):
        call("declineChatJoinRequest",chat_id=chat,user_id=uid);return True
    # Track before approval so an uncertain API result can still be reconciled.
    with db:db.execute("INSERT INTO channel_members VALUES(?,?,'pending') ON CONFLICT(chat_id,user_id) DO UPDATE SET state='pending'",(chat,uid))
    call("approveChatJoinRequest",chat_id=chat,user_id=uid)
    with db:
        db.execute("UPDATE channel_members SET state='active' WHERE chat_id=? AND user_id=?",(chat,uid))
        db.execute("DELETE FROM channel_invites WHERE link_hash=?",(fingerprint(link),))
    return True
def revoke_expired(db,call,now=None):
    chat=channel_id();now=int(time.time()) if now is None else now
    if not chat:return
    for row in db.execute("SELECT user_id FROM channel_members WHERE chat_id=? AND state IN ('active','pending')",(chat,)).fetchall():
        uid=row[0]
        if all_access(db,uid,now):continue
        try:
            member=call("getChatMember",chat_id=chat,user_id=uid)
            if member.get("status") in ("creator","administrator"):continue
            if member.get("status") not in ("left","kicked"):call("banChatMember",chat_id=chat,user_id=uid)
            with db:db.execute("UPDATE channel_members SET state='revoked' WHERE chat_id=? AND user_id=?",(chat,uid))
        except Exception:LOG.warning("Subscriber channel reconciliation failed")
    with db:db.execute("DELETE FROM channel_invites WHERE expires<=?",(now,))
def reminders(db,call,now=None):
    if os.getenv("RENEWAL_REMINDERS_ENABLED","false")!="true":return
    now=int(time.time()) if now is None else now
    rows=db.execute("""SELECT g.user_id,g.story_id,MAX(g.expires) expiry
        FROM grants g JOIN renewal_preferences p ON p.user_id=g.user_id AND p.enabled=1
        WHERE g.user_id<4503599627370496 AND g.revoked=0 AND (g.expires IS NULL OR g.expires>?)
        GROUP BY g.user_id,g.story_id
        HAVING COUNT(*)=COUNT(g.expires) AND MAX(g.expires)<=?
        ORDER BY expiry LIMIT 500""",(now,now+3*86400)).fetchall()
    for r in rows:
        uid,scope,expiry=r
        if scope!="*" and all_access(db,uid,now):continue
        with db:claimed=db.execute("INSERT OR IGNORE INTO renewal_notices VALUES(?,?,?)",(uid,scope,expiry)).rowcount
        if not claimed:continue
        try:call("sendMessage",chat_id=uid,text="A Story Universe pass expires within 3 days. Open the bot catalogue if you want to renew. No automatic charge will occur.")
        except Exception:LOG.warning("Renewal reminder unconfirmed")
def telegram_call(method,**data):
    token=os.environ["TELEGRAM_BOT_TOKEN"]
    req=urllib.request.Request(gateway.base()+"/bot"+token+"/"+method,data=json.dumps(data).encode(),headers={"Content-Type":"application/json"})
    with gateway.request(req,timeout=15) as r:obj=json.load(r)
    if not obj.get("ok"):raise RuntimeError("Telegram operation rejected")
    return obj["result"]
