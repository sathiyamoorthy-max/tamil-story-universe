"""Private, owner-authorized channel discovery. A history row grants no playback."""
import json
import re
import secrets
import time
import unicodedata
import urllib.error
from urllib.parse import urlsplit

import dealers
import media_controls
import owner_controls as controls
import telegram_vault as vault

CHAT = re.compile(r"-100[1-9][0-9]{0,12}")
SLUG = r"[A-Za-z][A-Za-z0-9_]{3,31}"
NUMBER = re.compile(r"(?<![^\W_])(?:episodes?|ep(?:isode)?s?\.?|part|chapter|எபிசோடு|பகுதி|அத்தியாயம்)[\s.:#_\-–]*(\d{1,7})(?!\d)",re.I)
EDITION = re.compile(r"\b(?:season|edition|version|vol(?:ume)?|s)\s*[-_. ]*\d+|(?:சீசன்|பதிப்பு)\s*\d+|(?:\badvance\b|\bearly access\b)",re.I)


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS channel_links(
        chat TEXT PRIMARY KEY, title TEXT NOT NULL, photo TEXT, sid TEXT REFERENCES stories(id),
        actor INTEGER NOT NULL, state TEXT NOT NULL, batch TEXT, reference TEXT, issue TEXT,
        cursor INTEGER DEFAULT 0, ceiling INTEGER DEFAULT 0, scanned INTEGER DEFAULT 0,
        generation INTEGER DEFAULT 1, finished INTEGER DEFAULT 0, due INTEGER DEFAULT 0, checked INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS channel_schedule ON channel_links(state,due);
    CREATE TABLE IF NOT EXISTS channel_connections(
        batch TEXT, source TEXT, actor INTEGER, state TEXT, chat TEXT, attempts INTEGER DEFAULT 0,
        due INTEGER DEFAULT 0, issue TEXT, PRIMARY KEY(batch,source));
    CREATE TABLE IF NOT EXISTS channel_inventory(
        chat TEXT REFERENCES channel_links(chat), mid INTEGER, kind TEXT, number INTEGER,
        title TEXT, seconds INTEGER, bytes INTEGER, issue TEXT, generation INTEGER,
        PRIMARY KEY(chat,mid));
    CREATE INDEX IF NOT EXISTS channel_episode ON channel_inventory(chat,kind,number);
    CREATE TABLE IF NOT EXISTS channel_jobs(
        id INTEGER PRIMARY KEY, actor INTEGER, chat TEXT, sid TEXT, kind TEXT, number INTEGER,
        mid INTEGER, destination TEXT, adapter TEXT, state TEXT, created INTEGER, due INTEGER DEFAULT 0,
        attempts INTEGER DEFAULT 0, issue TEXT DEFAULT '', archive_mid INTEGER, file_id TEXT,
        file_unique TEXT, UNIQUE(chat,mid));
    CREATE UNIQUE INDEX IF NOT EXISTS channel_slot ON channel_jobs(sid,kind,number)
        WHERE state NOT IN ('cancelled','held','duplicate');
    CREATE INDEX IF NOT EXISTS channel_work ON channel_jobs(state,due);
    CREATE TABLE IF NOT EXISTS channel_origins(
        sid TEXT, kind TEXT, number INTEGER, chat TEXT, mid INTEGER, reference TEXT,
        PRIMARY KEY(sid,kind,number));
    """)


def channel_id(value):
    value=value.strip()
    if CHAT.fullmatch(value):return value
    if value.startswith("t.me/"):value="https://"+value
    url=urlsplit(value)
    if url.scheme=="https" and url.netloc in ("t.me","telegram.me") and not url.fragment:
        private=re.fullmatch(r"/c/([1-9][0-9]{0,12})/(?:[1-9]\d*/)?[1-9]\d*/?",url.path)
        public=re.fullmatch("/("+SLUG+r")/(?:[1-9]\d*/)?[1-9]\d*/?",url.path)
        if private:return "-100"+private[1]
        if public:return "@"+public[1].lower()
    raise ValueError("சேனல் ID அல்லது t.me செய்தி இணைப்பை அனுப்பவும். Invite link வேண்டாம்.")


def submit(db,actor,text,bulk):
    controls.owner(actor)
    sources=list(dict.fromkeys(channel_id(x) for x in re.split(r"[\s,]+",text.strip()) if x))
    if not 1<=len(sources)<=(100 if bulk else 1):
        raise ValueError("ஒரு சேனல் மட்டும் அல்லது Bulk Connect வழியாக 100 வரை அனுப்பவும்.")
    if not vault.config()[0]:raise ValueError("முதலில் பொதுவான தனியார் சேமிப்பிடத்தை அமைக்கவும்.")
    batch=secrets.token_hex(6)
    with db:
        db.executemany("INSERT INTO channel_connections(batch,source,actor,state) VALUES(?,?,?,'waiting')",
                       ((batch,x,actor) for x in sources))
    return batch


def verify_channel(source,call):
    info=call("getChat",chat_id=source)
    chat=str(info.get("id",""))
    if (not CHAT.fullmatch(chat) or (not source.startswith("@") and chat!=source)
        or info.get("type")!="channel" or not info.get("title") or info.get("has_protected_content")):
        raise ValueError("சேனல் கிடைக்கவில்லை அல்லது உள்ளடக்கம் பாதுகாக்கப்பட்டுள்ளது.")
    bot=call("getMe")
    member=call("getChatMember",chat_id=chat,user_id=bot["id"])
    if member.get("status")!="administrator" or member.get("user",{}).get("id",bot["id"])!=bot["id"]:
        raise ValueError("இந்த bot-க்கு source channel admin அனுமதி தேவை.")
    return chat,info


def destination(db,chat,sid=None):
    common,_=vault.config()
    routes=vault.story_routes(common,db)
    if (not common or chat in {common,*routes.values()} or
        db.execute("SELECT 1 FROM retired_vault_routes WHERE chat=?",(chat,)).fetchone() or
        any(db.execute("SELECT 1 FROM "+t+" WHERE vault_chat=?",(chat,)).fetchone()
            for t in ("telegram_audio","video_assets"))):
        raise ValueError("சேமிப்பிடமும் மூலச் சேனலும் வெவ்வேறாக இருக்க வேண்டும்.")
    return routes.get(sid,common)


def clean(value,n=120):
    return " ".join(unicodedata.normalize("NFKC",str(value or "")).split())[:n]


def match(db,chat,title):
    old=vault.source_config(chat,db)
    candidates=set(old["aliases"].values()) if old else set()
    if not candidates:
        candidates={sid for sid,label in db.execute("SELECT id,title FROM stories UNION SELECT story_id,alias FROM story_title_aliases")
                    if vault.norm(label)==vault.norm(title)}
    if len(candidates)>1:raise ValueError("பல கதைகள் உள்ளன. Stories → Source mapping-ஐச் சரிபார்க்கவும்.")
    return next(iter(candidates),None),old


def active(db,link):
    if not link or link["state"]!="ready":raise ValueError("சேனல் செயலில் இல்லை.")
    controls.owner(link["actor"])
    chat,sid=link["chat"],link["sid"]
    src=vault.source_config(chat,db)
    if not src or sid not in src["aliases"].values() or src["rights_reference"]!=link["reference"]:
        raise ValueError("சேனல் அனுமதி மாறியுள்ளது.")
    if not db.execute("""SELECT 1 FROM stories s JOIN series_rights r ON r.story_id=s.id
            WHERE s.id=? AND s.licensed=1 AND length(trim(r.reference))>0""",(sid,)).fetchone() or controls.row(db,sid)["archived"]:
        raise ValueError("கதை உரிமையைச் சரிபார்க்கவும்.")
    dealers.active(db,chat)
    destination(db,chat,sid)
    return sid


def resolve(db,actor,source,batch,call):
    controls.owner(actor)
    chat,info=verify_channel(source,call)
    title=clean(info["title"])
    if not title:raise ValueError("சேனல் தலைப்பு இல்லை.")
    photo=(info.get("photo") or {}).get("big_file_id")
    sid,entry=match(db,chat,title)
    target=destination(db,chat,sid)
    media_controls.verify_private(target,call)
    if db.execute("SELECT 1 FROM managed_publisher_sources WHERE chat=? AND enabled=0",(chat,)).fetchone():
        raise ValueError("நிறுத்திய மூலத்தை முதலில் Stories வழியாக ஆய்வு செய்யவும்.")
    dealer=dealers.active(db,chat)
    if dealer and not entry:raise ValueError("Dealer mapping தேவை.")
    prior=db.execute("SELECT * FROM channel_links WHERE chat=?",(chat,)).fetchone()
    if prior and prior["sid"] and prior["sid"]!=sid:raise ValueError("முன்னைய mapping மாறியுள்ளது.")
    ref=entry["rights_reference"] if entry else None
    known=sid and ref and db.execute("""SELECT 1 FROM stories s JOIN series_rights r ON r.story_id=s.id
               WHERE s.id=? AND s.licensed=1 AND length(trim(r.reference))>0""",(sid,)).fetchone()
    if sid and controls.row(db,sid)["archived"]:raise ValueError("காப்பகத்தில் உள்ள கதையை முதலில் ஆய்வு செய்யவும்.")
    if prior and prior["state"] in ("paused","cancelled"):
        raise ValueError("Connected Channels → Resume தேர்ந்தெடுக்கவும்.")
    if entry and not known:raise ValueError("ஏற்கெனவே உள்ள கதையின் Rights மற்றும் License-ஐச் சரிபார்க்கவும்.")
    if prior and prior["reference"] and ref!=prior["reference"]:
        raise ValueError("உரிமம் மாறியுள்ளது. பழைய இணைப்பை ஆய்வு செய்யவும்.")
    with db:
        db.execute("""INSERT INTO channel_links(chat,title,photo,sid,actor,state,batch,reference)
            VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(chat) DO UPDATE SET
            title=excluded.title,photo=excluded.photo,state=excluded.state,batch=excluded.batch,
            reference=excluded.reference,sid=excluded.sid,actor=excluded.actor,issue=NULL,due=0""",
            (chat,title,photo,sid,actor,"ready" if known else "permission",batch,ref))
        if known and target==vault.config()[0]:
            db.execute("INSERT OR IGNORE INTO managed_vault_routes VALUES(?,?,?)",(sid,"",ref))
        controls.audit(db,actor,"connect_channel",chat,{"sid":sid,"known":bool(known)})
    return chat


def retry_time(exc,attempt):
    if isinstance(exc,urllib.error.HTTPError) and exc.code==429:
        try:return max(10,min(86400,int(json.loads(exc.read(4096))["parameters"]["retry_after"])))
        except Exception:return 120
    return min(3600,60*(2**attempt))


def connect_next(db,call,batch=None):
    now=int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        r=db.execute("""SELECT * FROM channel_connections WHERE state='waiting' AND due<=?
                    AND (? IS NULL OR batch=?) ORDER BY rowid LIMIT 1""",(now,batch,batch)).fetchone()
        if not r:return False
        key=(r["batch"],r["source"])
        db.execute("UPDATE channel_connections SET due=? WHERE batch=? AND source=?",(now+180,*key))
    try:
        chat=resolve(db,r["actor"],r["source"],r["batch"],call)
    except Exception as exc:
        transient=isinstance(exc,(OSError,TimeoutError)) and (not isinstance(exc,urllib.error.HTTPError) or exc.code in (429,502,503,504))
        delay=retry_time(exc,r["attempts"])
        hold=not transient or r["attempts"]>=3
        with db:
            db.execute("UPDATE channel_connections SET state=?,attempts=attempts+1,due=?,issue=? WHERE batch=? AND source=?",
                       ("failed" if hold else "waiting",now+delay,"Channel access, storage or mapping needs review",*key))
            if isinstance(exc,urllib.error.HTTPError) and exc.code==429:
                db.execute("UPDATE channel_connections SET due=max(due,?) WHERE state='waiting'",(now+delay,))
        return False
    with db:
        db.execute("UPDATE channel_connections SET state='resolved',chat=?,issue=NULL WHERE batch=? AND source=?",(chat,*key))
    return True


def authorize(db,actor,batch,expected):
    """Owner's explicit attestation for exactly the displayed, immutable source set."""
    controls.owner(actor)
    with db:
        db.execute("BEGIN IMMEDIATE")
        links,nonce=pending(db,actor,batch)
        if not links or nonce!=expected:raise ValueError("பட்டியல் மாறிவிட்டது. மீண்டும் சரிபார்க்கவும்.")
        for link in links:
            chat,title=link["chat"],link["title"]
            sid,entry=match(db,chat,title)
            if (entry or (sid!=link["sid"] and link["sid"] is not None) or dealers.active(db,chat)
                or db.execute("SELECT 1 FROM managed_publisher_sources WHERE chat=?",(chat,)).fetchone()):
                raise ValueError("மாற்றம் உள்ளது. மீண்டும் இணைக்கவும்.")
            destination(db,chat,sid)
            if sid and controls.row(db,sid)["archived"]:raise ValueError("Archived series")
            ref="Owner distribution declaration "+batch+" "+chat
            if not sid:
                sid=secrets.token_hex(16)
                db.execute("INSERT INTO stories(id,title,kind,plan,price,licensed) VALUES(?,?,'human','monthly',0,0)",(sid,title))
                controls.ensure(db,sid)
                db.execute("UPDATE story_controls SET sales=0,managed_packages=1 WHERE story_id=?",(sid,))
            # A suspended existing licence must be restored separately.
            if db.execute("SELECT 1 FROM series_rights WHERE story_id=?",(sid,)).fetchone() and not db.execute(
                    "SELECT 1 FROM stories WHERE id=? AND licensed=1",(sid,)).fetchone():
                raise ValueError("முந்தைய உரிமையை முதலில் ஆய்வு செய்யவும்.")
            db.execute("INSERT OR IGNORE INTO series_rights VALUES(?,?)",(sid,ref))
            db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
            if destination(db,chat,sid)==vault.config()[0]:
                db.execute("INSERT OR IGNORE INTO managed_vault_routes VALUES(?,?,?)",(sid,"",ref))
            db.execute("INSERT INTO managed_publisher_sources VALUES(?,?,?,1)",
                       (chat,ref,json.dumps({title:sid},ensure_ascii=False)))
            db.execute("UPDATE channel_links SET sid=?,state='ready',reference=?,due=0 WHERE chat=?",(sid,ref,chat))
            controls.audit(db,actor,"distribution_confirmed",chat,{"batch":batch,"sid":sid,"scope":"series, cover and channel posts"})
    return len(links)


def pending(db,actor,batch):
    import hashlib
    controls.owner(actor)
    rows=db.execute("SELECT * FROM channel_links WHERE batch=? AND actor=? AND state='permission' ORDER BY chat",
                    (batch,actor)).fetchall()
    material=[(r["chat"],r["title"],r["sid"]) for r in rows]
    return rows,hashlib.sha256(json.dumps(material).encode()).hexdigest()[:16]


def metadata(item):
    audio=item.get("audio") or item.get("video") or item.get("document") or {}
    if not audio:return
    name=clean(audio.get("file_name"),250)
    mime=audio.get("mime_type","")
    if item.get("audio") or mime.startswith("audio/") or name.lower().endswith((".m4a",".mp3",".aac",".ogg")):kind="audio"
    elif item.get("video") or mime.startswith("video/") or name.lower().endswith((".mp4",".mkv",".mov")):kind="video"
    else:return
    labels=[clean(x,512) for x in (item.get("caption"),audio.get("title"),name)]
    found=set()
    issue=""
    for text in labels:
        text=re.sub(r"\.(mp3|m4a|aac|mp4|mkv|mov|ogg)$","",text,flags=re.I).replace("_"," ")
        numbers=NUMBER.findall(text)
        if not numbers and re.fullmatch(r"\d{1,7}",text):numbers=[text]
        if not numbers:
            trailing=re.fullmatch(r"[^0-9]+[ _-](\d{1,6})",text)
            if trailing and not 1900<=int(trailing[1])<=2100:numbers=[trailing[1]]
        if not numbers:
            match=re.match(r"^(\d{1,7})\s*[-.]\s*\D",text)
            if match:numbers=[match[1]]
        found.update(map(int,numbers))
        if EDITION.search(text) or re.search(r"\d\s*[-–/]\s*\d",text):issue="edition/range"
    if len(found)!=1 or not 1<=next(iter(found),0)<=1000000:
        issue="number"
    if item.get("has_protected_content") or item.get("chat",{}).get("has_protected_content"):issue="protected"
    return dict(mid=int(item["message_id"]),kind=kind,number=next(iter(found)) if len(found)==1 and not issue else None,
                title=clean(labels[1] or labels[0] or labels[2]),seconds=int(audio.get("duration") or 0),
                bytes=int(audio.get("file_size") or 0),issue=issue)


def put(db,link,row):
    if row["kind"] not in ("audio","video") or not 0<row["mid"]<2**31 or row["seconds"]<0 or row["bytes"]<0:
        raise ValueError("Invalid metadata")
    if row["number"] is not None:dealers.integer(row["number"],1,1000000)
    db.execute("""INSERT INTO channel_inventory VALUES(?,?,?,?,?,?,?,?,?)
        ON CONFLICT(chat,mid) DO UPDATE SET kind=excluded.kind,number=excluded.number,
        title=excluded.title,seconds=excluded.seconds,bytes=excluded.bytes,issue=excluded.issue,generation=excluded.generation""",
        (link["chat"],row["mid"],row["kind"],row["number"],clean(row["title"]),row["seconds"],
         row["bytes"],clean(row["issue"],32),link["generation"]))


def history_page(db,chat,generation,cursor,ceiling,ids,items,done):
    """Commit one ordered page and its checkpoint atomically. IDs need not be contiguous."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        link=db.execute("SELECT * FROM channel_links WHERE chat=?",(chat,)).fetchone()
        active(db,link)
        if (generation!=link["generation"] or cursor!=link["cursor"] or ids!=sorted(set(ids))
            or len(ids)>100 or (not ids and not done) or any(not cursor<n<=ceiling for n in ids)
            or (cursor<link["ceiling"] and ceiling!=link["ceiling"])
            or (done and (ids[-1] if ids else cursor)!=ceiling)
            or ceiling<cursor or len(items)>len(ids) or len({x["mid"] for x in items})!=len(items)):
            raise ValueError("Stale or invalid page")
        for item in items:
            if item["mid"] not in ids:raise ValueError("Unbound message")
            put(db,link,item)
        now=int(time.time())
        if done:
            db.execute("DELETE FROM channel_inventory WHERE chat=? AND generation<>?",(chat,generation))
        db.execute("""UPDATE channel_links SET cursor=?,ceiling=?,scanned=scanned+?,finished=?,checked=?,due=?,issue=NULL WHERE chat=?""",
                   (ceiling if done else ids[-1],ceiling,len(ids),now if done else 0,now,now+900 if done else now+1,chat))


def live(db,msg):
    """Only handle channels explicitly connected here. Preserve legacy intake elsewhere."""
    chat=str(msg["chat"]["id"])
    link=db.execute("SELECT * FROM channel_links WHERE chat=?",(chat,)).fetchone()
    if not link:return False
    if link["state"]!="ready":return True
    try:sid=active(db,link)
    except ValueError:return True
    row=metadata(msg)
    if not row:return True
    with db:
        put(db,link,row)
    if row["issue"]:return True
    if db.execute("SELECT 1 FROM channel_jobs WHERE chat=? AND mid=?",(chat,row["mid"])).fetchone():return True
    if db.execute("SELECT count(*) FROM channel_inventory WHERE chat=? AND kind=? AND number=?",
                  (chat,row["kind"],row["number"])).fetchone()[0]!=1:return True
    # Multi-title dealer channels retain their own alias checks.
    entry=vault.source_config(chat,db)
    if set(entry["aliases"].values())!={sid}:return True
    caption=next(iter(entry["aliases"]))+" Episode "+str(row["number"])
    vault.enqueue(db,dict(msg,caption=caption))
    return True

def source(db,chat):
    return db.execute("SELECT * FROM channel_links WHERE chat=?",(chat,)).fetchone()


def remember_origin(db,chat,mid,sid,kind,number):
    link=source(db,chat)
    if link:
        if active(db,link)!=sid:raise ValueError("Channel mapping changed")
        db.execute("INSERT INTO channel_origins VALUES(?,?,?,?,?,?)",(sid,kind,number,chat,mid,link["reference"]))


def check_origin(db,sid,kind,n):
    row=db.execute("SELECT chat,reference FROM channel_origins WHERE sid=? AND kind=? AND number=?",(sid,kind,n)).fetchone()
    if row:
        link=source(db,row[0])
        if not link or link["reference"]!=row[1] or active(db,link)!=sid:raise ValueError("மூல உரிமையைச் சரிபார்க்கவும்.")


def inventory(db,actor,chat,kind):
    controls.owner(actor)
    link=source(db,chat)
    if not link or kind not in ("audio","video"):raise ValueError("Unknown channel")
    detected,indexed,unique,latest=db.execute("""SELECT count(*),count(number),count(distinct number),max(number)
            FROM channel_inventory WHERE chat=? AND kind=?""",(chat,kind)).fetchone()
    gaps=[]
    previous=0
    for n, in db.execute("""SELECT DISTINCT number FROM channel_inventory WHERE chat=? AND kind=? AND number IS NOT NULL
                           ORDER BY number""",(chat,kind)):
        if n>previous+1:
            gaps.append(str(n-1) if n==previous+2 else f"{previous+1}–{n-1}")
            if len(gaps)>=8:break
        previous=n
    table="telegram_audio" if kind=="audio" else "video_assets"
    imported,visible=db.execute(f"""SELECT count(*),count(v.number) FROM {table} t
        LEFT JOIN visible_{kind} v USING(story_id,number) WHERE t.story_id=? AND EXISTS
        (SELECT 1 FROM channel_inventory i WHERE i.chat=? AND i.kind=? AND i.number=t.number)""",
        (link["sid"],chat,kind)).fetchone()
    playable=0
    try:
        sid=active(db,link)
        common,_=vault.config()
        routes=[common,destination(db,chat,sid)]
        routes.extend(r[0] for r in db.execute("SELECT chat FROM retired_vault_routes WHERE story_id=?",(sid,)))
        marks=",".join("?" for _ in routes)
        playable=db.execute(f"""SELECT count(*) FROM {table} t JOIN visible_{kind} v USING(story_id,number)
            WHERE t.story_id=? AND t.vault_chat IN ({marks}) AND length(t.file_id) BETWEEN 1 AND 1024
            AND t.file_id NOT GLOB '*[^A-Za-z0-9_-]*'
            AND NOT EXISTS(SELECT 1 FROM telegram_inbox ti WHERE ti.file_unique=t.file_unique AND ti.file_id=t.file_id AND ti.protected=1)
            AND EXISTS(SELECT 1 FROM channel_inventory i WHERE i.chat=? AND i.kind=? AND i.number=t.number)
            AND NOT EXISTS(SELECT 1 FROM channel_origins o WHERE o.sid=t.story_id AND o.kind=? AND o.number=t.number AND o.chat<>?)
            AND NOT EXISTS(SELECT 1 FROM dealer_receipts dr WHERE dr.sid=t.story_id AND dr.kind=? AND dr.number=t.number
                AND (dr.chat<>? OR dr.digest<>v.digest))""",(sid,*routes,chat,kind,kind,chat,kind,chat)).fetchone()[0]
        if not controls.row(db,sid)["playback"]:playable=0
    except ValueError:pass
    return dict(detected=detected,indexed=unique,latest=latest,duplicates=indexed-unique,playable=playable,
                gaps=gaps,missing=(latest or 0)-unique,held=detected-indexed,imported=imported,visible=visible)


def verify_slot(db,job):
    from intake_ops import enabled,globally_enabled
    chat,kind,n=job["chat"],job["kind"],job["number"]
    link=source(db,chat)
    sid=active(db,link)
    controls.owner(job["actor"])
    if (sid!=job["sid"] or not enabled(db,sid) or not globally_enabled(db) or
        destination(db,chat,sid)!=job["destination"] or
        set(vault.source_config(chat,db)["aliases"].values())!={sid}):
        raise ValueError("Source, destination or authorization changed")
    dealers.check(db,chat,sid,kind,n)
    row=db.execute("SELECT * FROM channel_inventory WHERE chat=? AND kind=? AND number=? LIMIT 2",
                   (chat,kind,n)).fetchall()
    if len(row)!=1 or row[0]["mid"]!=job["mid"] or row[0]["issue"]:raise ValueError("Ambiguous source")
    table="episodes" if kind=="audio" else "video_assets"
    if db.execute("SELECT 1 FROM "+table+" WHERE story_id=? AND number=?",(sid,n)).fetchone():
        raise ValueError("Already stored")
    if (db.execute("SELECT 1 FROM intake_copy_reservations WHERE story_id=? AND kind=? AND number=?",(sid,kind,n)).fetchone()
        or db.execute("SELECT 1 FROM telegram_inbox WHERE chat=? AND message=? AND state NOT IN ('cancelled','review')",(chat,job["mid"])).fetchone()):
        raise ValueError("Existing delivery requires review")
    return row[0]


def start(db,actor,chat,adapter,kind,*,interval=None):
    """Explicit small batches only. A metadata scan never schedules a file download."""
    import gateway
    controls.owner(actor)
    low,high=interval if interval is not None else (1,1000000)
    if (type(low)!=int or type(high)!=int or not 1<=low<=high<=1000000
            or (interval is not None and high-low>=10)):
        raise ValueError("ஒரு எண் அல்லது அதிகபட்சம் 10 பகுதிகள் வரை அனுப்பவும்.")
    if adapter not in ("file-copy","save-pro") or kind not in ("audio","video"):raise ValueError("Invalid adapter")
    with db:
        db.execute("BEGIN IMMEDIATE")
        link=source(db,chat)
        sid=active(db,link)
        dealer=dealers.active(db,chat)
        if dealer and dealer["interface"] not in ("channel",adapter):raise ValueError("Use registered dealer interface")
        if not link["finished"]:raise ValueError("முதலில் முழு வரலாற்றைச் சரிபார்க்கவும்.")
        target=destination(db,chat,sid)
        table="episodes" if kind=="audio" else "video_assets"
        candidates=db.execute(f"""SELECT i.number,min(i.mid) FROM channel_inventory i
            WHERE i.chat=? AND i.kind=? AND i.number BETWEEN ? AND ?
              AND NOT EXISTS(SELECT 1 FROM {table} x WHERE x.story_id=? AND x.number=i.number)
              AND NOT EXISTS(SELECT 1 FROM channel_jobs j WHERE j.chat=i.chat AND j.mid=i.mid AND j.state<>'cancelled')
            GROUP BY i.number HAVING count(*)=1 AND max(i.bytes) BETWEEN 1 AND ? ORDER BY i.number LIMIT 100""",
            (chat,kind,low,high,sid,gateway.limit())).fetchall()
        count=0
        for n,mid in candidates:
            job=dict(chat=chat,actor=actor,sid=sid,kind=kind,number=n,mid=mid,destination=target)
            try:verify_slot(db,job)
            except ValueError:continue
            count+=db.execute("""INSERT OR IGNORE INTO channel_jobs(actor,chat,sid,kind,number,mid,destination,adapter,state,created)
                    VALUES(?,?,?,?,?,?,?,?,'queued',?) ON CONFLICT(chat,mid) DO UPDATE SET state='queued',attempts=0,
                    due=0,issue='',adapter=excluded.adapter,created=excluded.created WHERE state='cancelled' AND archive_mid IS NULL""",
                    (actor,chat,sid,kind,n,mid,target,adapter,int(time.time()))).rowcount
            if count>=10:break
        controls.audit(db,actor,"start_"+adapter,chat,{"kind":kind,"queued":count})
    return count


def process_one(db,call,download=None,probe=None):
    """Persist the send boundary. Only a confirmed rate refusal permits replay of a forward."""
    import gateway
    from video_library import media_probe
    from intake_ops import globally_enabled
    if not globally_enabled(db):return
    now=int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""UPDATE channel_jobs SET state='uncertain',issue='verify archive before recovery'
                   WHERE state='copying' AND due<=?""",(now,))
        job=db.execute("""SELECT j.* FROM channel_jobs j JOIN channel_links l USING(chat)
                WHERE l.state='ready' AND j.state IN ('queued','checking') AND j.due<=?
                ORDER BY j.due,j.id LIMIT 1""",(now,)).fetchone()
        if not job:return
        key=job["id"]
        db.execute("UPDATE channel_jobs SET due=? WHERE id=?",(now+3600,key))
    phase="before"
    try:
        chat,target,kind,n=job["chat"],job["destination"],job["kind"],job["number"]
        info=verify_slot(db,job)
        if not 0<info["bytes"]<=gateway.limit():raise ValueError("Size review")
        verify_channel(chat,call)
        media_controls.verify_private(target,call)
        if job["state"]=="queued":
            with db:
                db.execute("BEGIN IMMEDIATE")
                verify_slot(db,job)
                if not db.execute("UPDATE channel_jobs SET state='copying' WHERE id=? AND state='queued'",(key,)).rowcount:return
            phase="forward"
            msg=call("forwardMessage",chat_id=target,from_chat_id=chat,message_id=job["mid"],
                     protect_content=True,disable_notification=True)
            phase="sent"
            origin=msg.get("forward_origin",{})
            part=msg.get(kind,{})
            received=metadata({k:msg[k] for k in (kind,"message_id","caption") if k in msg})
            if (str(msg.get("chat",{}).get("id"))!=target or origin.get("type")!="channel"
                or str(origin.get("chat",{}).get("id"))!=chat or origin.get("message_id")!=job["mid"]
                or not received or received["number"]!=n or received["bytes"]!=info["bytes"]
                or not part.get("file_id") or not part.get("file_unique_id")):
                raise ValueError("Forward evidence mismatch")
            with db:
                db.execute("""UPDATE channel_jobs SET state='checking',archive_mid=?,file_id=?,file_unique=?,attempts=0
                              WHERE id=?""",(msg["message_id"],part["file_id"],part["file_unique_id"],key))
            job=db.execute("SELECT * FROM channel_jobs WHERE id=?",(key,)).fetchone()
        phase="check"
        verify_slot(db,job)
        sha,mime,pcm=(probe or media_probe)((download or vault.fetch_audio)(job["file_id"]),kind)
        with db:
            db.execute("BEGIN IMMEDIATE")
            verify_slot(db,job)
            if db.execute("SELECT state FROM channel_jobs WHERE id=?",(key,)).fetchone()[0]!="checking":return
            row=dict(chat=chat,message=job["mid"],file_id=job["file_id"],file_unique=job["file_unique"])
            vault.index_copy(db,row,kind,job["sid"],n,sha,mime,pcm,target,job["archive_mid"])
            db.execute("UPDATE channel_jobs SET state='stored',issue='' WHERE id=?",(key,))
    except Exception as exc:
        rate=isinstance(exc,urllib.error.HTTPError) and exc.code==429
        safe=phase in ("before","check") or (rate and phase=="forward")
        transient=isinstance(exc,(OSError,TimeoutError)) and (not isinstance(exc,urllib.error.HTTPError) or exc.code in (429,502,503,504))
        retry=safe and transient and job["attempts"]<3
        state=("checking" if job["archive_mid"] else "queued") if retry else ("held" if safe else "uncertain")
        reason="retry" if retry else ("verify archive before recovery" if not safe else "rights, size, slot or file review")
        delay=retry_time(exc,job["attempts"])
        with db:
            db.execute("""UPDATE channel_jobs SET state=?,issue=?,due=?,attempts=attempts+1
                WHERE id=? AND state NOT IN ('cancelled','stored')""",(state,reason,now+delay,key))
            if rate:db.execute("UPDATE channel_jobs SET due=max(due,?) WHERE state IN ('checking','queued')",(now+delay,))


def control(db,actor,chat,action):
    controls.owner(actor)
    link=source(db,chat)
    if not link or not link["reference"]:raise ValueError("இணைப்பு அனுமதி தேவை.")
    with db:
        if action in ("pause","resume","cancel"):
            state={"pause":"paused","resume":"ready","cancel":"cancelled"}[action]
            db.execute("UPDATE channel_links SET state=?,due=0 WHERE chat=?",(state,chat))
            if action=="resume":
                active(db,source(db,chat))
                db.execute("UPDATE channel_links SET cursor=0,ceiling=0,scanned=0,finished=0,generation=generation+1 WHERE chat=?",(chat,))
            if action=="cancel":
                db.execute("UPDATE channel_jobs SET state='cancelled' WHERE chat=? AND state='queued'",(chat,))
        elif action=="retry":
            active(db,link)
            db.execute("""UPDATE OR IGNORE channel_jobs SET state=CASE WHEN archive_mid IS NULL THEN 'queued' ELSE 'checking' END,
                attempts=0,due=0,issue='' WHERE state='held' AND chat=?""",(chat,))
            db.execute("UPDATE channel_links SET due=0 WHERE chat=?",(chat,))
        elif action=="sync":
            active(db,link)
            db.execute("""UPDATE channel_links SET cursor=0,ceiling=0,scanned=0,generation=generation+1,finished=0,due=0
                        WHERE chat=? AND (finished>0 OR issue IS NOT NULL)""",(chat,))
            db.execute("UPDATE channel_links SET due=0 WHERE chat=?",(chat,))
        else:raise ValueError("Unknown action")
        controls.audit(db,actor,"channel_"+action,chat,{})


def tick(db):
    for _ in range(3):
        if not connect_next(db,vault.api):break
    process_one(db,vault.api)
