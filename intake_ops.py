"""Operational controls for authorized Telegram intake; never requests third-party bot history."""
import os,time
from datetime import datetime
from zoneinfo import ZoneInfo

def init_ops(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS intake_pauses(story_id TEXT PRIMARY KEY REFERENCES stories(id));
    CREATE TABLE IF NOT EXISTS intake_deferred(chat TEXT,message INTEGER,story_id TEXT NOT NULL,PRIMARY KEY(chat,message));
    CREATE TABLE IF NOT EXISTS intake_retryable(chat TEXT,message INTEGER,PRIMARY KEY(chat,message));
    CREATE TABLE IF NOT EXISTS intake_digest(day TEXT PRIMARY KEY);
    """)

def enabled(db,sid):
    return not db.execute("SELECT 1 FROM intake_pauses WHERE story_id=?",(sid,)).fetchone()

def set_enabled(db,actor,sid,on):
    from owner_controls import owner,audit,ensure
    owner(actor)
    if type(on)!=bool:raise ValueError("Expected on/off")
    with db:
        db.execute("BEGIN IMMEDIATE");ensure(db,sid)
        if on:
            db.execute("DELETE FROM intake_pauses WHERE story_id=?",(sid,))
            db.execute("UPDATE telegram_inbox SET state='queued',reason='' WHERE state='paused' AND EXISTS(SELECT 1 FROM intake_deferred d WHERE d.chat=telegram_inbox.chat AND d.message=telegram_inbox.message AND d.story_id=?)",(sid,))
            db.execute("DELETE FROM intake_deferred WHERE story_id=?",(sid,))
        else:db.execute("INSERT OR IGNORE INTO intake_pauses VALUES(?)",(sid,))
        audit(db,actor,"telegram_intake_enabled",sid,on)

def defer(db,row,sid):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if enabled(db,sid):return False
        db.execute("INSERT OR REPLACE INTO intake_deferred VALUES(?,?,?)",(row["chat"],row["message"],sid))
        db.execute("UPDATE telegram_inbox SET state='paused',reason='Story intake paused' WHERE chat=? AND message=?",(row["chat"],row["message"]))
    return True

def failure(db,row,exc):
    """Unknown copy outcomes stay quarantined; only confirmed pre-copy network or mapping failures retry."""
    import urllib.error
    key=(row["chat"],row["message"])
    with db:
        cur=db.execute("SELECT state FROM telegram_inbox WHERE chat=? AND message=?",key).fetchone()
        if not cur:return
        db.execute("DELETE FROM intake_retryable WHERE chat=? AND message=?",key)
        if cur[0]=="copying":
            db.execute("UPDATE telegram_inbox SET reason='Copy outcome unknown; reconcile archive manually' WHERE chat=? AND message=?",key)
            return
        if cur[0]!="queued":return
        reason=str(exc)[:160] if isinstance(exc,ValueError) else type(exc).__name__
        db.execute("UPDATE telegram_inbox SET state='review',reason=? WHERE chat=? AND message=?",(reason,*key))
        # Only known pre-copy failures, revalidated on every attempt.
        mapping_error=isinstance(exc,ValueError) and str(exc) in (
            "Source not approved","Unrecognized episode label","Ambiguous story or episode","Story not licensed")
        if isinstance(exc,(urllib.error.URLError,TimeoutError)) or mapping_error:
            db.execute("INSERT OR IGNORE INTO intake_retryable VALUES(?,?)",key)

def retry(db,actor,chat,message):
    from owner_controls import owner,audit
    owner(actor)
    if not isinstance(chat,str) or not chat.lstrip("-").isdigit() or type(message)!=int or message<1:raise ValueError("Invalid import identifier")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM intake_retryable WHERE chat=? AND message=?",(chat,message)).fetchone():raise ValueError("Not a verified pre-copy network or mapping failure. Review archive; do not blindly retry.")
        if db.execute("UPDATE telegram_inbox SET state='queued',reason='' WHERE chat=? AND message=? AND state='review'",(chat,message)).rowcount!=1:raise ValueError("Import state changed")
        db.execute("DELETE FROM intake_retryable WHERE chat=? AND message=?",(chat,message))
        audit(db,actor,"retry_intake",chat,{"message":message})

def gaps(db,sid,kind):
    if kind not in ("audio","video"):raise ValueError("Invalid format")
    table="episodes" if kind=="audio" else "video_assets"
    numbers=[r[0] for r in db.execute("SELECT number FROM "+table+" WHERE story_id=? ORDER BY number",(sid,))]
    observed=len(numbers)
    ranges=[];last=0;missing=0
    for n in numbers:
        if n>last+1:
            missing+=n-last-1
            if len(ranges)<12:ranges.append((last+1,n-1))
        last=n
    expected=0
    if kind=="audio":
        expected=db.execute("SELECT COUNT(*) FROM expected_episodes x WHERE story_id=? AND number>? AND NOT EXISTS(SELECT 1 FROM episodes e WHERE e.story_id=x.story_id AND e.number=x.number)",(sid,last)).fetchone()[0]
    return {"stored":observed,"highest":last,"gaps":missing,"ranges":ranges,"expected_beyond":expected}

def series_summary(db,actor,sid):
    from owner_controls import owner
    owner(actor)
    out=[]
    for kind in ("audio","video"):
        x=gaps(db,sid,kind)
        spans=", ".join(str(a) if a==b else f"{a}-{b}" for a,b in x["ranges"]) or "none"
        out.append(f"{kind.title()}: {x['stored']} stored; latest {x['highest']}; gaps from 1: {x['gaps']} ({spans}); expected beyond latest: {x['expected_beyond']}")
    return "\n".join(out)+"\nGaps are numerical indicators, not proof a publisher released the missing episodes. Hidden episodes are counted as stored."

def report(db):
    counts={r[0]:r[1] for r in db.execute("SELECT state,COUNT(*) FROM telegram_inbox GROUP BY state")}
    return "Owner intake report (current queue)\n"+(" · ".join(f"{k}: {v}" for k,v in sorted(counts.items())) or "No imports")+"\nPaused series: "+str(db.execute("SELECT COUNT(*) FROM intake_pauses").fetchone()[0])+"\nSafe retries: "+str(db.execute("SELECT COUNT(*) FROM intake_retryable").fetchone()[0])+"\nReview unknown titles and uncertain copies in Storage & Imports."

def digest(db,call,now=None):
    from business_controls import bootstrap
    if os.getenv("OWNER_INTAKE_DIGEST_ENABLED","false").lower()!="true":return False
    owner,_=bootstrap()
    now=now or datetime.now(ZoneInfo("Asia/Kolkata"))
    if not owner or now.hour<19:return False
    day=now.date().isoformat()
    with db:
        if not db.execute("INSERT OR IGNORE INTO intake_digest VALUES(?)",(day,)).rowcount:return False
    # At-most-once delivery attempts. Never send to customer chats.
    call("sendMessage",chat_id=owner,text=report(db))
    return True
