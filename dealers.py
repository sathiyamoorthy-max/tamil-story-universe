"""Owner-confirmed catalogue overlays. A listing never creates a playable episode."""
import hashlib
import json
import re
import time
from collections import defaultdict

from owner_controls import audit, owner
from source_trust import canonical, verify_manifest


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS dealer_scans(
      sid TEXT, kind TEXT, cursor INTEGER DEFAULT 0, due INTEGER NOT NULL DEFAULT 0,
      first INTEGER, last INTEGER, gaps INTEGER, held INTEGER, checked INTEGER,
      PRIMARY KEY(sid,kind));
    CREATE TABLE IF NOT EXISTS dealers(id TEXT PRIMARY KEY, name TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS dealer_sources(
      chat TEXT PRIMARY KEY, dealer TEXT NOT NULL REFERENCES dealers(id),
      interface TEXT NOT NULL, rights TEXT NOT NULL, valid_from INTEGER NOT NULL,
      expires INTEGER NOT NULL, priority INTEGER NOT NULL, reliability INTEGER NOT NULL,
      interval INTEGER NOT NULL, state TEXT NOT NULL, checkpoint INTEGER DEFAULT 0,
      synced INTEGER DEFAULT 0, next_sync INTEGER DEFAULT 0, failures INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS dealer_history(
      id INTEGER PRIMARY KEY, chat TEXT NOT NULL, event TEXT NOT NULL,
      created INTEGER NOT NULL, detail TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS dealer_editions(
      sid TEXT PRIMARY KEY REFERENCES stories(id), language TEXT, edition TEXT);
    CREATE TABLE IF NOT EXISTS dealer_titles(
      dealer TEXT REFERENCES dealers(id), provider_id TEXT, sid TEXT REFERENCES dealer_editions(sid),
      PRIMARY KEY(dealer,provider_id), UNIQUE(dealer,sid));
    CREATE TABLE IF NOT EXISTS dealer_catalogue(
      chat TEXT REFERENCES dealer_sources(chat),sid TEXT REFERENCES dealer_editions(sid),
      kind TEXT,number INTEGER,release TEXT,quality INTEGER,complete INTEGER,digest TEXT,
      PRIMARY KEY(chat,sid,kind,number));
    CREATE TRIGGER IF NOT EXISTS dealer_recheck AFTER INSERT ON dealer_catalogue BEGIN
        INSERT INTO dealer_scans(sid,kind) VALUES(NEW.sid,NEW.kind)
        ON CONFLICT(sid,kind) DO UPDATE SET cursor=0,due=0;
    END;
    CREATE TRIGGER IF NOT EXISTS dealer_rescan AFTER DELETE ON dealer_catalogue BEGIN
        UPDATE dealer_scans SET cursor=0,due=0 WHERE sid=OLD.sid AND kind=OLD.kind;
    END;
    INSERT OR IGNORE INTO dealer_scans(sid,kind) SELECT DISTINCT sid,kind FROM dealer_catalogue;
    CREATE INDEX IF NOT EXISTS dealer_slots ON dealer_catalogue(sid,kind,number);
    CREATE TABLE IF NOT EXISTS dealer_issues(
      chat TEXT PRIMARY KEY, reason TEXT NOT NULL, created INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS dealer_notices(
      chat TEXT, event TEXT, created INTEGER, sent INTEGER DEFAULT 0,PRIMARY KEY(chat,event));
    CREATE TABLE IF NOT EXISTS dealer_waiting(
      chat TEXT,message INTEGER,sid TEXT,kind TEXT,number INTEGER,due INTEGER,
      PRIMARY KEY(chat,message), FOREIGN KEY(chat,message) REFERENCES telegram_inbox(chat,message));
    CREATE INDEX IF NOT EXISTS waiting_due ON dealer_waiting(due);
    CREATE TRIGGER IF NOT EXISTS dealer_wait_done AFTER UPDATE OF state ON telegram_inbox
      WHEN NEW.state<>'paused' BEGIN
        DELETE FROM dealer_waiting WHERE chat=NEW.chat AND message=NEW.message;
      END;
    CREATE TABLE IF NOT EXISTS dealer_receipts(
      sid TEXT, kind TEXT, number INTEGER, chat TEXT, checkpoint INTEGER, digest TEXT,
      PRIMARY KEY(sid,kind,number));
    """)


def integer(x, low, high):
    if type(x) is not int or not low <= x <= high:
        raise ValueError("Number outside permitted range")
    return x


def label(x, limit=80):
    if not isinstance(x, str) or not x.strip() or len(x) > limit or any(ord(c) < 32 for c in x):
        raise ValueError("Invalid label")
    return x.strip()


def history(db, chat, event, detail=""):
    db.execute("INSERT INTO dealer_history(chat,event,created,detail) VALUES(?,?,?,?)",
               (chat, event, int(time.time()), detail))


def register(db, actor, v):
    """Register a separate, already approved publisher. Never turn storage into a dealer."""
    from telegram_vault import config, source_config, story_routes
    owner(actor)
    chat = label(v.get("chat"), 20)
    dealer, name = label(v.get("dealer")), label(v.get("name"))
    interface = v.get("interface")
    if interface not in ("channel", "file-copy", "save-pro", "export"):
        raise ValueError("Unsupported interface")
    start = integer(v.get("valid_from"), 1, 32503680000)
    end = integer(v.get("expires"), start+1, 32503680000)
    if not re.fullmatch("-100[0-9]+", chat):
        raise ValueError("Approved publisher channel required")
    with db:
        db.execute("BEGIN IMMEDIATE")
        common, _ = config()
        entry = source_config(chat, db)
        if not entry or chat == common or chat in story_routes(common, db).values():
            raise ValueError("Approve a separate delivery source first")
        if db.execute("SELECT 1 FROM dealer_sources WHERE chat=?", (chat,)).fetchone():
            raise ValueError("Use a new channel for rotation")
        db.execute("INSERT OR IGNORE INTO dealers VALUES(?,?)", (dealer, name))
        if db.execute("SELECT name FROM dealers WHERE id=?", (dealer,)).fetchone()[0] != name:
            raise ValueError("Dealer identifier is already in use")
        db.execute("""INSERT INTO dealer_sources
            (chat,dealer,interface,rights,valid_from,expires,priority,reliability,interval,state)
            VALUES(?,?,?,?,?,?,?,?,?,'active')""",
            (chat, dealer, interface, label(entry["rights_reference"], 240), start, end,
             integer(v.get("priority", 50), 0, 100), integer(v.get("reliability", 50), 0, 100),
             integer(v.get("interval", 3600), 300, 604800)))
        history(db, chat, "registered")
        audit(db, actor, "dealer_register", chat, {"dealer":dealer, "expires":end})


def mapping(db, actor, v):
    owner(actor)
    chat, sid = label(v.get("chat")), label(v.get("sid"))
    provider = label(v.get("provider_id"))
    edition = label(v.get("edition"), 40).casefold()
    lang = label(v.get("language"), 12).casefold()
    with db:
        db.execute("BEGIN IMMEDIATE")
        source = active(db, chat)
        if not source or sid not in aliases(db, source):
            raise ValueError("Approve this exact story at the source first")
        dealer = source["dealer"]
        db.execute("INSERT OR IGNORE INTO dealer_editions VALUES(?,?,?)", (sid,lang,edition))
        if tuple(db.execute("SELECT language,edition FROM dealer_editions WHERE sid=?", (sid,)).fetchone()) != (lang,edition):
            raise ValueError("Different edition or language needs a separate story")
        db.execute("INSERT OR IGNORE INTO dealer_titles VALUES(?,?,?)", (dealer,provider,sid))
        if not db.execute("SELECT 1 FROM dealer_titles WHERE dealer=? AND provider_id=? AND sid=?",
                          (dealer,provider,sid)).fetchone():
            raise ValueError("Conflicting story identity requires review")
        audit(db, actor, "dealer_title", sid, [dealer,provider,lang,edition])


def change(db, actor, chat, state):
    owner(actor)
    if state not in ("paused", "active", "archived", "revoked"):
        raise ValueError("Invalid source state")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM dealer_sources WHERE chat=?", (chat,)).fetchone()
        if not row or row["state"] == "revoked" or (state == "active" and
                (row["expires"] <= time.time() or not aliases(db, row))):
            raise ValueError("Cannot reopen missing, expired or revoked rights")
        db.execute("UPDATE dealer_sources SET state=?,failures=0,next_sync=0 WHERE chat=?", (state,chat))
        db.execute("UPDATE dealer_waiting SET due=0 WHERE sid IN (SELECT sid FROM dealer_catalogue WHERE chat=?)",(chat,))
        history(db, chat, state)
        audit(db, actor, "dealer_status", chat, state)


def aliases(db, source):
    from telegram_vault import source_config
    entry = source_config(source["chat"], db)
    if entry and entry["rights_reference"].strip() == source["rights"]:
        return set(entry["aliases"].values())
    return set()


def active(db, chat):
    row = db.execute("SELECT * FROM dealer_sources WHERE chat=?", (chat,)).fetchone()
    if row and (row["state"] != "active" or not row["valid_from"] <= time.time() < row["expires"]
                or not aliases(db, row)):
        raise ValueError("Dealer authorization inactive")
    return row


def expand(spec):
    """Accept sparse sets like 1-3,5,9-12. Reject repeated or oversized ranges."""
    result = set()
    for part in label(spec, 8192).split(","):
        match = re.fullmatch(r"([1-9][0-9]{0,5})(?:-([1-9][0-9]{0,5}))?", part.strip())
        if not match:
            raise ValueError("Invalid episode list")
        a, b = int(match[1]), int(match[2] or match[1])
        if b < a or b-a+1+len(result) > 10000:
            raise ValueError("Invalid episode range or limit exceeded")
        group = range(a, b+1)
        if not result.isdisjoint(group):
            raise ValueError("Ambiguous episode numbering")
        result.update(group)
    return result


def publish(db, chat, doc, *, actor=None, key=None):
    """Atomic full snapshot per channel, authenticated either by owner or a source-specific key."""
    if actor is not None:
        owner(actor)
    else:
        verify_manifest(doc, key)
    now = int(time.time())
    if (not isinstance(doc, dict) or doc.get("source") != chat or doc.get("authorized") is not True
            or doc.get("protected") is not False or len(canonical(doc)) > 262144):
        raise ValueError("Unapproved snapshot")
    integer(doc.get("created"), now-7*86400, now+300)
    seq = integer(doc.get("sequence"), 1, 2**53-1)
    items = doc.get("items")
    if not isinstance(items, list) or len(items) > 500:
        raise ValueError("Invalid snapshot")
    with db:
        db.execute("BEGIN IMMEDIATE")
        src = active(db, chat)
        if not src or seq <= src["checkpoint"]:
            raise ValueError("Stale or unknown snapshot")
        approved = aliases(db, src)
        titles = {r["provider_id"]:r for r in db.execute("""SELECT * FROM dealer_titles
                   JOIN dealer_editions USING(sid) WHERE dealer=?""", (src["dealer"],))}
        records = {}
        for item in items:
            if not isinstance(item,dict):
                raise ValueError("Invalid catalogue entry")
            m = titles.get(label(item.get("provider_id")))
            if not m or m["sid"] not in approved or (m["language"],m["edition"]) != (item.get("language"),item.get("edition")):
                raise ValueError("Unconfirmed provider ID, edition or language")
            kind, release = item.get("kind"), item.get("release")
            complete = item.get("complete")
            quality = integer(item.get("quality"), 0, 100)
            if kind not in ("audio","video") or release not in ("regular","advance") or type(complete) is not bool:
                raise ValueError("Invalid format, completeness or release")
            numbers = expand(item.get("episodes"))
            hashes = item.get("sha256", {})
            if (not isinstance(hashes,dict) or not set(hashes) <= {str(n) for n in numbers}
                    or any(not isinstance(h,str) or not re.fullmatch("[0-9a-f]{64}", h) for h in hashes.values())):
                raise ValueError("Invalid episode checksums")
            for n in numbers:
                slot = (m["sid"],kind,n)
                if slot in records or len(records) >= 10000:
                    raise ValueError("Conflicting numbering or snapshot limit exceeded")
                records[slot] = (chat,*slot,release,quality,int(complete),hashes.get(str(n)))
        db.execute("UPDATE dealer_waiting SET due=0 WHERE sid IN (SELECT sid FROM dealer_catalogue WHERE chat=?)",(chat,))
        db.execute("DELETE FROM dealer_catalogue WHERE chat=?", (chat,))
        db.executemany("INSERT INTO dealer_catalogue VALUES(?,?,?,?,?,?,?,?)", records.values())
        db.execute("""UPDATE dealer_sources SET checkpoint=?,synced=?,failures=0,next_sync=?+interval
                      WHERE chat=?""", (seq,now,now,chat))
        db.execute("UPDATE dealer_waiting SET due=0 WHERE sid IN (SELECT sid FROM dealer_catalogue WHERE chat=?)",(chat,))
        db.execute("DELETE FROM dealer_issues WHERE chat=?", (chat,))
        history(db,chat,"snapshot",f"{seq} / {len(records)}")
        if actor is not None:
            audit(db,actor,"dealer_snapshot",chat,[seq,len(records),hashlib.sha256(canonical(doc)).hexdigest()])
    return len(records)


def choices(db, sid, kind, first, last):
    """Sort all viable sources once. Cross-source hash disagreements require review."""
    if kind not in ("audio","video"):
        raise ValueError("Invalid format")
    now = int(time.time())
    sources = {}
    groups = defaultdict(list)
    for row in db.execute("""SELECT c.*,s.rights,s.priority,s.reliability,s.dealer FROM dealer_catalogue c
            JOIN dealer_sources s USING(chat) JOIN stories t ON t.id=c.sid
            LEFT JOIN story_controls b ON b.story_id=t.id
            WHERE c.sid=? AND c.kind=? AND c.number BETWEEN ? AND ? AND s.state='active'
            AND s.valid_from<=? AND s.expires>? AND t.licensed=1 AND COALESCE(b.archived,0)=0
            ORDER BY c.complete DESC,c.quality DESC,s.priority DESC,s.reliability DESC,c.chat""",
            (sid,kind,first,last,now,now)):
        if row["chat"] not in sources:
            sources[row["chat"]] = sid in aliases(db,row)
        if sources[row["chat"]]:
            groups[row["number"]].append(row)
    return groups


def select(rows, stored=None):
    valid = [r for r in rows if r["complete"]]
    hashes = {r["digest"] for r in valid if r["digest"]}
    if len(hashes) > 1 or (stored and hashes and stored not in hashes):
        return "conflict", None
    if stored:
        return "stored", None
    if not valid:
        return "incomplete", None
    if len({r["release"] for r in valid}) > 1:
        return "release_review", None
    return "missing", valid[0]


def compare(db, actor, sid, kind, first, last):
    owner(actor)
    integer(first,1,999999)
    integer(last,first,min(first+999,999999))
    groups = choices(db,sid,kind,first,last)
    table = "episodes" if kind=="audio" else "video_assets"
    stored = dict(db.execute(f"SELECT number,digest FROM {table} WHERE story_id=? AND number BETWEEN ? AND ?",
                             (sid,first,last)))
    out = dict(stored=sorted(stored),regular=[],advance=[],missing=[],conflict=[],
               incomplete=[],release_review=[],selected={},unavailable=[])
    for n in range(first,last+1):
        rows = groups.get(n, [])
        for release in {r["release"] for r in rows if r["complete"]}:
            out[release].append(n)
        if not rows:
            if n not in stored:
                out["unavailable"].append(n)
            continue
        state, selected = select(rows,stored.get(n))
        if state != "stored":
            out[state].append(n)
        if selected:
            out["selected"][n] = selected["chat"]
    return out


class Waiting(ValueError):
    """Only pre-download metadata gaps may wake on a new snapshot or selection."""
    def __init__(self, sid, kind, number):
        super().__init__("Awaiting current authorized catalogue selection")
        self.slot = (sid,kind,number)


def wake(db, now):
    from intake_ops import globally_enabled
    if not globally_enabled(db):
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        for chat,message,sid,kind,n in db.execute("""SELECT chat,message,sid,kind,number
                FROM dealer_waiting WHERE due<=? ORDER BY due LIMIT 25""",(now,)).fetchall():
            key=(chat,message)
            table="episodes" if kind=="audio" else "video_assets"
            stored=db.execute(f"SELECT digest FROM {table} WHERE story_id=? AND number=?",(sid,n)).fetchone()
            try:
                from provider_hub import source_of
                check(db,source_of(db,chat,message),sid,kind,n)
                state,reason="queued",""
            except Waiting:
                if not stored:
                    db.execute("UPDATE dealer_waiting SET due=? WHERE chat=? AND message=?",(now+3600,*key))
                    continue
                state,reason="review","Episode now indexed. Check version before replacement"
            except ValueError:
                state,reason="review","Dealer rights or media conflict"
            db.execute("UPDATE telegram_inbox SET state=?,reason=? WHERE chat=? AND message=? AND state='paused'",
                       (state,reason,*key))


def check(db, chat, sid, kind, n, digest=None, *, receipt=False):
    """Enforce at download, before external effects, and in the indexing transaction."""
    src = active(db,chat)
    if not src:
        return
    if db.execute("SELECT 1 FROM provider_pauses WHERE source=?",(chat,)).fetchone():
        if digest:raise ValueError("Source paused before copy")
        raise Waiting(sid,kind,n)
    rows = choices(db,sid,kind,n,n).get(n,[])
    state, chosen = select(rows)
    if not digest and (not rows or (chosen and chosen["chat"]!=chat)):
        raise Waiting(sid,kind,n)
    if not chosen or chosen["chat"] != chat:
        raise ValueError("Dealer selection requires review")
    hashes = {r["digest"] for r in rows if r["complete"] and r["digest"]}
    if digest and hashes and digest not in hashes:
        raise ValueError("Dealer checksum mismatch")
    window = db.execute("SELECT 1 FROM advance_windows WHERE sid=? AND kind=? AND number=?",
                        (sid,kind,n)).fetchone()
    if chosen["release"] == "advance" and not window:
        raise ValueError("Owner advance window required")
    if receipt:
        db.execute("INSERT INTO dealer_receipts VALUES(?,?,?,?,?,?)",
                   (sid,kind,n,chat,src["checkpoint"],digest))


def origin(db, row, sid, kind, n):
    record = db.execute("SELECT * FROM deliveries WHERE sid=? AND kind=? AND episode=?", (sid,kind,n)).fetchone()
    if record and record["state"] != "stored":
        if (record["archive"],record["message"]) != (row["chat"],row["message"]):
            raise ValueError("Unresolved export requires archive confirmation")
        return record["source"]
    from provider_hub import source_of
    return source_of(db,row["chat"],row["message"])


def dashboard(db, actor):
    owner(actor)
    def rows(sql):
        return [dict(r) for r in db.execute(sql)]
    return dict(sources=rows("""SELECT s.*,d.name,i.reason FROM dealer_sources s JOIN dealers d ON d.id=s.dealer
                   LEFT JOIN dealer_issues i USING(chat) ORDER BY s.expires DESC LIMIT 200"""),
                mappings=rows("SELECT * FROM dealer_titles JOIN dealer_editions USING(sid) LIMIT 500"),
                history=rows("SELECT * FROM dealer_history ORDER BY id DESC LIMIT 50"),
                imports=rows("SELECT state,COUNT(*) total FROM telegram_inbox GROUP BY state"),
                deliveries=rows("SELECT sid,kind,episode,state,started FROM deliveries ORDER BY started DESC LIMIT 50"))


def problem(db, chat, reason, auth=False):
    from contextlib import nullcontext
    with nullcontext() if db.in_transaction else db:
        now = int(time.time())
        old = db.execute("SELECT failures FROM dealer_sources WHERE chat=?", (chat,)).fetchone()
        if not old:
            return
        failures = old[0]+1
        reason = label(reason,120)
        db.execute("INSERT OR REPLACE INTO dealer_issues VALUES(?,?,?)", (chat,reason,now))
        db.execute("""UPDATE dealer_sources SET failures=?,next_sync=?,
            state=CASE WHEN state='active' AND ? THEN 'paused' ELSE state END WHERE chat=?""",
            (failures,now+min(86400,300*2**min(failures,8)),int(auth or failures>=4),chat))
        history(db,chat,"held",reason)
        db.execute("INSERT OR IGNORE INTO dealer_notices(chat,event,created) VALUES(?,?,?)",(chat,"review",now))


def scan(db,now):
    """Reconcile bounded windows, including sparse holes. This never downloads by itself."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        for sid,kind,cursor in db.execute("""SELECT sid,kind,cursor FROM dealer_scans
                WHERE due<=? ORDER BY due,sid,kind LIMIT 4""",(now,)).fetchall():
            first=db.execute("SELECT MIN(number) FROM dealer_catalogue WHERE sid=? AND kind=? AND number>?",
                             (sid,kind,cursor)).fetchone()[0]
            if first is None:
                db.execute("DELETE FROM dealer_scans WHERE sid=? AND kind=?",(sid,kind))
                continue
            last=min(first+249,999999)
            table="episodes" if kind=="audio" else "video_assets"
            stored=dict(db.execute(f"SELECT number,digest FROM {table} WHERE story_id=? AND number BETWEEN ? AND ?",
                                   (sid,first,last)))
            states=[select(rows,stored.get(n))[0] for n,rows in choices(db,sid,kind,first,last).items()]
            more=db.execute("SELECT 1 FROM dealer_catalogue WHERE sid=? AND kind=? AND number>? LIMIT 1",
                            (sid,kind,last)).fetchone()
            db.execute("""UPDATE dealer_scans SET cursor=?,due=?,first=?,last=?,gaps=?,held=?,checked=?
              WHERE sid=? AND kind=?""",(last if more else 0,now+(60 if more else 900),first,last,
              states.count("missing"),sum(state not in ("missing","stored") for state in states),now,sid,kind))


def tick(db):
    """Optional read-only per-source drop. No bot polling or fetching channel history."""
    import os
    from pathlib import Path
    now = int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        for chat, expires in db.execute("""SELECT chat,expires FROM dealer_sources
                WHERE state IN ('active','paused') AND expires<=?""", (now+3*86400,)).fetchall():
            event = "expired" if expires<=now else "expires within 72h"
            db.execute("INSERT OR IGNORE INTO dealer_notices(chat,event,created) VALUES(?,?,?)",(chat,event,now))
            if expires<=now:
                db.execute("UPDATE dealer_sources SET state='expired' WHERE chat=?", (chat,))
                history(db,chat,event)
    scan(db,now)
    wake(db,now)
    if os.getenv("DEALER_SYNC_ENABLED") != "true":
        return
    root = Path(os.environ["DEALER_ROOT"])
    keys = json.loads(os.environ["DEALER_KEYS_JSON"])
    if root.resolve()!=root or not root.is_dir() or not isinstance(keys,dict):
        raise ValueError("Invalid dealer directory")
    for row in db.execute("""SELECT * FROM dealer_sources WHERE state='active' AND valid_from<=?
            AND expires>? AND next_sync<=? ORDER BY next_sync,chat LIMIT 10""",(now,now,now)).fetchall():
        chat = row["chat"]
        with db:
            if not db.execute("""UPDATE dealer_sources SET next_sync=?+interval
                     WHERE chat=? AND state='active' AND next_sync<=?""", (now,chat,now)).rowcount:
                continue
        if chat not in keys:
            continue  # Manual / owner-managed.
        try:
            path = root/(chat+".json")
            if path.resolve()!=path or not path.is_file() or path.stat().st_size>262144:
                raise ValueError("Missing or invalid snapshot")
            with path.open("rb") as f:
                doc = json.loads(f.read(262145))
            if not isinstance(keys[chat],str) or list(keys.values()).count(keys[chat])!=1:
                raise PermissionError
            verify_manifest(doc,keys[chat])
            if doc.get("source")!=chat:
                raise PermissionError
            if doc.get("sequence") != row["checkpoint"] or not row["checkpoint"]:
                publish(db,chat,doc,key=keys[chat])
        except (PermissionError,ValueError,OSError,TypeError,RecursionError) as e:
            auth = isinstance(e,PermissionError) or "authentication" in str(e) or "signature" in str(e)
            problem(db,chat,"Authentication failed" if auth else "Check snapshot, rights and mappings",auth)


def notify(db, call):
    import os
    from business_controls import bootstrap
    uid = bootstrap()[0]
    if not uid or os.getenv("INTEGRATION_ALERTS_ENABLED")!="true":
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute("SELECT chat,event FROM dealer_notices WHERE sent=0 ORDER BY created LIMIT 10").fetchall()
        db.executemany("UPDATE dealer_notices SET sent=1 WHERE chat=? AND event=?",rows)
    if rows:
        call("sendMessage",chat_id=uid,text="Owner · TSU\n"+"\n".join(f"{c} · {e}" for c,e in rows))
