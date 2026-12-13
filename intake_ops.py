"""Operational controls for authorized Telegram intake; never requests third-party bot history."""
import os,time
from datetime import datetime
from zoneinfo import ZoneInfo

def init_ops(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS intake_backoff(
        chat TEXT,message INTEGER,attempt INTEGER NOT NULL,due INTEGER NOT NULL,
        PRIMARY KEY(chat,message),
        FOREIGN KEY(chat,message) REFERENCES telegram_inbox(chat,message) ON DELETE CASCADE
    );
    CREATE TRIGGER IF NOT EXISTS clear_intake_backoff AFTER UPDATE OF state ON telegram_inbox
    WHEN NEW.state NOT IN ('queued','paused')
    BEGIN
        DELETE FROM intake_backoff WHERE chat=NEW.chat AND message=NEW.message;
    END;
    CREATE TABLE IF NOT EXISTS intake_pauses(story_id TEXT PRIMARY KEY REFERENCES stories(id));
    CREATE TABLE IF NOT EXISTS intake_deferred(chat TEXT,message INTEGER,story_id TEXT NOT NULL,PRIMARY KEY(chat,message));
    CREATE TABLE IF NOT EXISTS intake_retryable(chat TEXT,message INTEGER,PRIMARY KEY(chat,message));
    CREATE TABLE IF NOT EXISTS intake_digest(day TEXT PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS intake_global_pause(id INTEGER PRIMARY KEY CHECK(id=1));
    CREATE TABLE IF NOT EXISTS intake_copy_reservations(
        chat TEXT NOT NULL,message INTEGER NOT NULL,kind TEXT NOT NULL,
        story_id TEXT NOT NULL,number INTEGER NOT NULL,file_unique TEXT NOT NULL,
        digest TEXT NOT NULL,fingerprint TEXT,vault TEXT NOT NULL,started INTEGER NOT NULL,
        PRIMARY KEY(chat,message),UNIQUE(kind,story_id,number),UNIQUE(kind,file_unique),
        UNIQUE(kind,digest),UNIQUE(fingerprint),
        FOREIGN KEY(chat,message) REFERENCES telegram_inbox(chat,message)
    );
    """)
    with db:
        db.execute("BEGIN IMMEDIATE")
        columns={r[1] for r in db.execute("PRAGMA table_info(intake_copy_reservations)")}
        if "vault" not in columns:
            db.execute("ALTER TABLE intake_copy_reservations ADD COLUMN vault TEXT NOT NULL DEFAULT ''")
        if "started" not in columns:
            db.execute("ALTER TABLE intake_copy_reservations ADD COLUMN started INTEGER NOT NULL DEFAULT 0")

def enabled(db,sid):
    return not db.execute("SELECT 1 FROM intake_pauses WHERE story_id=?",(sid,)).fetchone()

def globally_enabled(db):
    return not db.execute("SELECT 1 FROM intake_global_pause WHERE id=1").fetchone()

def set_global(db,actor,on):
    from owner_controls import owner,audit
    owner(actor)
    if type(on)!=bool:
        raise ValueError("Expected on/off")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if on:
            db.execute("DELETE FROM intake_global_pause WHERE id=1")
        else:
            db.execute("INSERT OR IGNORE INTO intake_global_pause VALUES(1)")
        audit(db,actor,"telegram_global_intake","telegram",on)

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

def can_process(db,row,sid):
    """Check state and both pause controls within the caller's write transaction."""
    key=(row["chat"],row["message"])
    current=db.execute("SELECT state FROM telegram_inbox WHERE chat=? AND message=?",key).fetchone()
    if not current or current[0]!="queued" or not globally_enabled(db):
        return False
    if db.execute("SELECT 1 FROM intake_backoff WHERE chat=? AND message=? AND due>?",(*key,int(time.time()))).fetchone():
        return False
    if enabled(db,sid):
        return True
    db.execute("INSERT OR REPLACE INTO intake_deferred VALUES(?,?,?)",(*key,sid))
    db.execute("UPDATE telegram_inbox SET state='paused',reason='Story intake paused' WHERE chat=? AND message=?",key)
    return False

def defer(db,row,sid):
    with db:
        db.execute("BEGIN IMMEDIATE")
        return not can_process(db,row,sid)

def reserve_copy(db,row,kind,sid,number,digest,fingerprint,vault,revalidate):
    """Persist exclusive ownership before issuing Telegram copyMessage."""
    key=(row["chat"],row["message"])
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not can_process(db,row,sid):
            return False
        revalidate()
        table={"audio":"episodes","video":"video_assets"}[kind]
        if db.execute(f"SELECT 1 FROM {table} WHERE (story_id=? AND number=?) OR digest=?",
                      (sid,number,digest)).fetchone():
            raise ValueError("Episode or file already stored")
        files={"audio":"telegram_audio","video":"video_assets"}[kind]
        if db.execute(f"SELECT 1 FROM {files} WHERE file_unique=?",(row["file_unique"],)).fetchone():
            raise ValueError("Telegram file already stored")
        if fingerprint and db.execute("SELECT 1 FROM audio_fingerprints WHERE digest=?",(fingerprint,)).fetchone():
            raise ValueError("Duplicate audio content")
        if not db.execute("""INSERT OR IGNORE INTO intake_copy_reservations
                             VALUES(?,?,?,?,?,?,?,?,?,?)""",
                          (*key,kind,sid,number,row["file_unique"],digest,fingerprint,vault,int(time.time()))).rowcount:
            raise ValueError("Conflicting active or uncertain copy; review the archive")
        db.execute("""UPDATE telegram_inbox SET state='copying',
                      reason='Copy started; reconcile against archive if interrupted'
                      WHERE chat=? AND message=?""",key)
        return True

def complete_copy(db,row):
    """Complete an import in the same transaction that writes catalogue records."""
    key=(row["chat"],row["message"])
    db.execute("UPDATE telegram_inbox SET state='stored',reason='' WHERE chat=? AND message=?",key)
    db.execute("DELETE FROM intake_copy_reservations WHERE chat=? AND message=?",key)

def identifier(chat,message):
    if not isinstance(chat,str) or not chat.lstrip("-").isascii() or not chat.lstrip("-").isdigit() or len(chat)>20 or type(message)!=int or not 0<message<2**63:
        raise ValueError("Invalid import identifier")

def cancel(db,actor,chat,message):
    from owner_controls import owner,audit
    owner(actor)
    identifier(chat,message)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("""UPDATE telegram_inbox SET state='cancelled',reason='Cancelled by owner'
                             WHERE chat=? AND message=? AND state IN ('queued','paused','review')""",
                          (chat,message)).rowcount:
            raise ValueError("Only queued, paused and review imports can be cancelled")
        db.execute("DELETE FROM intake_deferred WHERE chat=? AND message=?",(chat,message))
        db.execute("DELETE FROM intake_retryable WHERE chat=? AND message=?",(chat,message))
        audit(db,actor,"cancel_intake",chat,{"message":message})

def due_imports(db):
    return db.execute("""SELECT i.* FROM telegram_inbox i
        LEFT JOIN intake_backoff b USING(chat,message)
        WHERE i.state='queued' AND (b.due IS NULL OR b.due<=?)
        ORDER BY i.rowid LIMIT 5""",(int(time.time()),)).fetchall()

def failure(db,row,exc,*,automatic=False):
    """Unknown copy outcomes stay quarantined; only confirmed pre-copy network or mapping failures retry."""
    import urllib.error
    key=(row["chat"],row["message"])
    with db:
        db.execute("BEGIN IMMEDIATE")
        cur=db.execute("SELECT state FROM telegram_inbox WHERE chat=? AND message=?",key).fetchone()
        if not cur or cur[0]!="queued":return
        db.execute("DELETE FROM intake_retryable WHERE chat=? AND message=?",key)
        from dealers import Waiting
        from provider_hub import source_of
        if isinstance(exc,Waiting) and db.execute("SELECT 1 FROM dealer_sources WHERE chat=?",(source_of(db,*key),)).fetchone():
            db.execute("INSERT OR IGNORE INTO dealer_waiting VALUES(?,?,?,?,?,?)",(*key,*exc.slot,int(time.time())+3600))
            db.execute("UPDATE telegram_inbox SET state='paused',reason=? WHERE chat=? AND message=?",(str(exc),*key))
            return
        transient=isinstance(exc,(urllib.error.URLError,TimeoutError))
        if isinstance(exc,urllib.error.HTTPError):
            transient=exc.code in (408,429,500,502,503,504)
        if isinstance(exc,urllib.error.HTTPError) and exc.code in (401,403):
            from dealers import problem
            problem(db,row["chat"],"Provider access denied",auth=True)
        if automatic and transient:
            now=int(time.time())
            previous=db.execute("SELECT attempt,due FROM intake_backoff WHERE chat=? AND message=?",key).fetchone()
            if previous and previous[1]>now:
                return
            attempt=previous[0] if previous else 0
            delays=(60,300,1800)
            if attempt<len(delays):
                delay=delays[attempt]
                if isinstance(exc,urllib.error.HTTPError) and exc.headers:
                    hint=exc.headers.get("Retry-After","")
                    if hint.isascii() and hint.isdigit() and len(hint)<=9:
                        delay=max(delay,int(hint))
                db.execute("INSERT OR REPLACE INTO intake_backoff VALUES(?,?,?,?)",(*key,attempt+1,now+delay))
                db.execute("UPDATE telegram_inbox SET reason=? WHERE chat=? AND message=?",
                           (f"Download retry {attempt+1}/{len(delays)}",*key))
                return
        reason=str(exc)[:160] if isinstance(exc,ValueError) else type(exc).__name__
        db.execute("UPDATE telegram_inbox SET state='review',reason=? WHERE chat=? AND message=?",(reason,*key))
        # Only known pre-copy failures, revalidated on every attempt.
        mapping_error=isinstance(exc,ValueError) and str(exc) in (
            "Source not approved","Unrecognized episode label","Ambiguous story or episode","Story not licensed")
        if transient or mapping_error:
            db.execute("INSERT OR IGNORE INTO intake_retryable VALUES(?,?)",key)

def retry(db,actor,chat,message):
    from owner_controls import owner,audit
    owner(actor)
    identifier(chat,message)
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
    return "Owner intake report (current queue)\n"+(" · ".join(f"{k}: {v}" for k,v in sorted(counts.items())) or "No imports")+"\nGlobal Telegram intake: "+("ON" if globally_enabled(db) else "PAUSED")+"\nPaused series: "+str(db.execute("SELECT COUNT(*) FROM intake_pauses").fetchone()[0])+"\nSafe retries: "+str(db.execute("SELECT COUNT(*) FROM intake_retryable").fetchone()[0])+"\nReview unknown titles and uncertain copies in Storage & Imports."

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
    from release_services import inbox
    todo=inbox(db,owner)
    summary=(f"\nPending Stars: {todo['payments']} · Web: {todo['web']+todo['upi']}"
             f"\nPrice proposals: {todo['prices']} · Plans ending in 7 days: {todo['expiring_scopes']}")
    call("sendMessage",chat_id=owner,text=report(db)+summary)
    return True
