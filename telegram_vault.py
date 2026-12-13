"""Authorized Telegram audio vault. No history scraping or protected-source copying."""
import gateway
import os,re,json,time,hashlib,unicodedata,urllib.request,io,subprocess
from pathlib import Path
LIMIT=20*1024*1024
def init_vault(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS telegram_inbox(chat TEXT,message INTEGER,caption TEXT,file_id TEXT,file_unique TEXT,size INTEGER,protected INTEGER,state TEXT DEFAULT 'queued',reason TEXT,PRIMARY KEY(chat,message));
    CREATE TABLE IF NOT EXISTS telegram_audio(story_id TEXT,number INTEGER,file_id TEXT NOT NULL,file_unique TEXT UNIQUE NOT NULL,vault_chat TEXT NOT NULL,vault_message INTEGER NOT NULL,PRIMARY KEY(story_id,number),FOREIGN KEY(story_id,number) REFERENCES episodes(story_id,number));
    CREATE INDEX IF NOT EXISTS tg_queue_state ON telegram_inbox(state);
    """)
    from owner_media_intake import init_intake
    init_intake(db)
    from intake_ops import init_ops
    init_ops(db)
    import delivery
    delivery.init(db)
def norm(s):
    return " ".join(unicodedata.normalize("NFKC",s).casefold().split())
def config():
    if os.getenv("TELEGRAM_VAULT_ENABLED","false")!="true": return None,{}
    vault=os.getenv("TELEGRAM_VAULT_CHAT_ID","")
    if not re.fullmatch(r"-100\d+",vault): return None,{}
    sources=json.loads(os.getenv("TELEGRAM_VAULT_SOURCES_JSON","{}"))
    if not isinstance(sources,dict): raise ValueError("Invalid sources")
    return vault,sources
def story_routes(common,db=None):
    """Dedicated destinations are private, operator-provisioned channels."""
    routes=json.loads(os.getenv("TELEGRAM_STORY_CHANNELS_JSON","{}"))
    if not isinstance(routes,dict) or any(not isinstance(s,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}",s) or not isinstance(c,str) or not re.fullmatch(r"-100\d+",c) for s,c in routes.items()):
        raise ValueError("Invalid dedicated channel mapping")
    if db is not None:
        for sid,chat in db.execute("SELECT story_id,chat FROM managed_vault_routes"):
            if chat:routes[sid]=chat
            else:routes.pop(sid,None)
    if common in routes.values() or len(set(routes.values()))!=len(routes):
        raise ValueError("Dedicated channels must be unique and distinct from common storage")
    return routes

def storage_target(common,sid,source,db=None):
    routes=story_routes(common,db)
    if db is not None and source not in routes.values() and db.execute("SELECT 1 FROM retired_vault_routes WHERE chat=?",(source,)).fetchone():raise ValueError("Retired archive; new intake disabled")
    owners={chat:story for story,chat in routes.items()}
    if source in owners and owners[source]!=sid:
        raise ValueError("Story does not match dedicated source channel")
    # Existing owned audio is indexed in place. Never move protected archives.
    if source==common or source in owners: return source
    return routes.get(sid,common)

def source_config(chat,db=None):
    vault,sources=config()
    if vault and db is not None:
        route=db.execute("SELECT story_id,rights_reference FROM managed_vault_routes WHERE chat=? AND chat<>''",(chat,)).fetchone()
        if route:
            sid=route[0];names=[r[0] for r in db.execute("SELECT title FROM stories WHERE id=? UNION SELECT alias FROM story_title_aliases WHERE story_id=?",(sid,sid))]
            return {"rights_reference":route[1],"aliases":{name:sid for name in names}}
        if db.execute("SELECT 1 FROM retired_vault_routes WHERE chat=?",(chat,)).fetchone():return None
        managed=db.execute("SELECT reference,aliases,enabled FROM managed_publisher_sources WHERE chat=?",(chat,)).fetchone()
        if managed:return {"rights_reference":managed[0],"aliases":json.loads(managed[1])} if managed[2] else None
    entry=sources.get(chat)
    if not vault or not isinstance(entry,dict) or not entry.get("rights_reference") or not isinstance(entry.get("aliases"),dict): return None
    return entry
def parse(caption,aliases):
    # Full explicit title and one episode number; no guessing from arbitrary numbers.
    s=norm(caption)
    m=re.fullmatch(r"(.+?)\s*[-–:|]?\s+(?:episode|ep\.?|எபிசோடு|அத்தியாயம்)\s*[:#-]?\s*(\d{1,6})(?:\.(?:mp3|m4a|mp4))?",s)
    if not m: raise ValueError("Unrecognized episode label")
    name=m[1].strip(" -–:|")
    ids={v for k,v in aliases.items() if isinstance(k,str) and isinstance(v,str) and norm(k)==name}
    n=int(m[2])
    if len(ids)!=1 or not 1<=n<=1000000: raise ValueError("Ambiguous story or episode")
    return ids.pop(),n
def parse_source(caption,aliases,chat,common,db=None):
    """A bare episode number is safe only inside a mapped, authorized single-story archive."""
    owners={channel:story for story,channel in story_routes(common,db).items()}
    owner=owners.get(chat)
    if owner and owner in aliases.values():
        m=re.fullmatch(r"(?:(?:episode|ep\.?|எபிசோடு|அத்தியாயம்)\s*[:#-]?\s*)?(\d{1,6})(?:\.(?:mp3|m4a|mp4))?",norm(caption))
        if m and 1<=int(m[1])<=1000000:
            return owner,int(m[1])
    return parse(caption,aliases)
def enqueue(db,m,*,delivery_sha=None):
    chat=str(m.get("chat",{}).get("id",""))
    if not source_config(chat,db): return False
    from dealers import active
    try:active(db,chat)
    except ValueError:return False
    audio=m.get("audio") or m.get("video") or m.get("document") or {}
    kind="video" if m.get("video") or str(audio.get("mime_type","")).startswith("video/") or str(audio.get("file_name","")).lower().endswith(".mp4") else "audio"
    if not audio.get("file_id") or not audio.get("file_unique_id"): return False
    caption=m.get("caption") or audio.get("file_name") or ""
    if not isinstance(caption,str): return False
    size=audio.get("file_size",0)
    protected=bool(m.get("has_protected_content") or m.get("chat",{}).get("has_protected_content"))
    with db:
        if delivery_sha:
            db.execute("UPDATE deliveries SET message=?,state='sent' WHERE digest=?",(m["message_id"],delivery_sha))
        db.execute("INSERT OR IGNORE INTO telegram_inbox(chat,message,caption,file_id,file_unique,size,protected) VALUES(?,?,?,?,?,?,?)",(chat,m["message_id"],caption[:1000],audio["file_id"],audio["file_unique_id"],size if type(size)==int else 0,int(protected)))
        db.execute("INSERT OR IGNORE INTO vault_media_kind VALUES(?,?,?)",(chat,m["message_id"],kind))
    return True
def api(method,**data):
    token=os.environ["TELEGRAM_BOT_TOKEN"]
    req=urllib.request.Request(gateway.base()+"/bot"+token+"/"+method,data=json.dumps(data).encode(),headers={"Content-Type":"application/json"})
    timeout = 600 if method=="sendDocument" else 25
    if method in ("sendDocument", "getFile") and gateway.base()!=gateway.CLOUD:
        timeout = 1800
    with gateway.request(req,timeout=timeout) as r: obj=json.load(r)
    if not obj.get("ok"): raise RuntimeError("Telegram API rejected")
    return obj["result"]
def fetch_audio(file_id,call=api):
    obj=call("getFile",file_id=file_id)
    if gateway.base()!=gateway.CLOUD:return gateway.local_file(obj)
    path=obj.get("file_path","")
    if not isinstance(path,str) or not re.fullmatch(r"[a-zA-Z0-9_./-]+",path) or path.startswith("/") or ".." in path.split("/"): raise ValueError("Invalid Telegram file path")
    if obj.get("file_size",0)>LIMIT: raise ValueError("Telegram cloud download limit")
    url="https://api.telegram.org/file/bot"+os.environ["TELEGRAM_BOT_TOKEN"]+"/"+path
    with gateway.request(url,timeout=40) as r: data=r.read(LIMIT+1)
    if not data or len(data)>LIMIT: raise ValueError("Invalid audio size")
    return data
def inspect_audio(data):
    if not data or len(data)>LIMIT: raise ValueError("Invalid audio size")
    r=subprocess.run(["ffprobe","-v","error","-f","mp3","-show_entries","stream=codec_name,codec_type","-of","json","pipe:0"],input=data,capture_output=True,timeout=60,check=True)
    streams=json.loads(r.stdout).get("streams",[])
    if not streams or any(x.get("codec_type")!="audio" or x.get("codec_name")!="mp3" for x in streams): raise ValueError("MP3 required")
    result=subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-f","mp3","-i","pipe:0","-map","0:a:0","-ac","1","-ar","16000","-f","hash","-hash","sha256","-"],input=data,capture_output=True,timeout=90,check=True)
    fingerprint=result.stdout.decode().strip().split("=")[-1]
    if not re.fullmatch(r"[a-f0-9]{64}",fingerprint): raise ValueError("Audio fingerprint invalid")
    return hashlib.sha256(data).hexdigest(),fingerprint
def update(db,row,state,reason=""):
    with db: db.execute("UPDATE telegram_inbox SET state=?,reason=? WHERE chat=? AND message=? AND state='queued'",(state,reason,row["chat"],row["message"]))

def resolve_import(db,row):
    from owner_media_intake import resolve
    owned=resolve(db,row)
    vault,_=config();entry=source_config(row["chat"],db) if not owned else None
    if not vault or (not owned and not entry): raise ValueError("Source not approved")
    if row["size"]>gateway.limit(): raise ValueError("File exceeds configured Telegram limit")
    import channel_sync
    linked=channel_sync.source(db,row["chat"])
    if linked:channel_sync.active(db,linked)
    sid,n=owned or parse_source(row["caption"],entry["aliases"],row["chat"],vault,db)
    vault=storage_target(vault,sid,row["chat"],db)
    if row["protected"] and row["chat"]!=vault: raise ValueError("Protected external source; request publisher delivery")
    licensed=db.execute("""SELECT 1 FROM stories s LEFT JOIN story_controls c ON c.story_id=s.id
                           WHERE s.id=? AND s.licensed=1 AND COALESCE(c.archived,0)=0""",(sid,)).fetchone()
    if not licensed: raise ValueError("Story not licensed")
    from dealers import check,origin
    fmt=db.execute("SELECT kind FROM vault_media_kind WHERE chat=? AND message=?",(row["chat"],row["message"])).fetchone()
    kind=fmt[0] if fmt else "audio"
    check(db,origin(db,row,sid,kind,n),sid,kind,n)
    return sid,n,vault,bool(owned)

def copy_into_vault(db,row,kind,route,digest,fingerprint,call):
    from intake_ops import reserve_copy
    sid,n,vault,owned=route
    def revalidate():
        from delivery import verify_received
        verify_received(db,row,sid,kind,n,digest)
        from dealers import check,origin
        check(db,origin(db,row,sid,kind,n),sid,kind,n,digest)
        if resolve_import(db,row)!=route:
            raise ValueError("Source or storage changed; review required")
    from miniapp_mode import bot_only
    if bot_only() and row["chat"]!=vault:
        from media_controls import verify_private
        verify_private(vault,call)
    if not reserve_copy(db,row,kind,sid,n,digest,fingerprint,vault,revalidate):
        return None
    if row["chat"]==vault:
        return row["message"]
    result=call("copyMessage",chat_id=vault,from_chat_id=row["chat"],message_id=row["message"],
                protect_content=True,**({"caption":row["caption"]} if owned else {}))
    mid=result["message_id"]
    if type(mid)!=int or mid<1:
        raise ValueError("Archive copy has no confirmed message ID")
    return mid

def process(db,row,call=api,download=fetch_audio,inspect=None):
    from intake_ops import defer
    route=resolve_import(db,row)
    sid,n,vault,_=route
    if defer(db,row,sid):return
    old=db.execute("SELECT story_id,number FROM telegram_audio WHERE file_unique=?",(row["file_unique"],)).fetchone()
    if old:
        if (old[0],old[1])==(sid,n): update(db,row,"duplicate");return
        raise ValueError("Same file labelled as another episode")
    if db.execute("SELECT 1 FROM episodes WHERE story_id=? AND number=?",(sid,n)).fetchone(): raise ValueError("Episode already exists; conflict review")
    data=download(row["file_id"])
    if inspect is None:
        from video_library import media_probe
        sha,mime,pcm=media_probe(data,"audio")
    else:
        sha,pcm=inspect(data);mime="audio/mpeg"
    mid=copy_into_vault(db,row,"audio",route,sha,pcm,call)
    if mid is None:return
    with db:
        db.execute("BEGIN IMMEDIATE")
        index_copy(db,row,"audio",sid,n,sha,mime,pcm,vault,mid)

def index_copy(db,row,kind,sid,n,sha,mime,pcm,vault,mid,*,original=None):
    from dealers import check,origin
    check(db,origin(db,original or row,sid,kind,n),sid,kind,n,sha,receipt=True)
    if not db.execute("SELECT 1 FROM stories WHERE id=? AND licensed=1",(sid,)).fetchone():
        raise ValueError("License changed during delivery")
    from intake_ops import complete_copy
    if kind=="audio":
        db.execute("INSERT INTO episodes VALUES(?,?,?,?)",(sid,n,sha,"telegram:"+sha))
        db.execute("INSERT INTO telegram_audio VALUES(?,?,?,?,?,?)",(sid,n,row["file_id"],row["file_unique"],vault,mid))
        db.execute("INSERT INTO audio_fingerprints VALUES(?,?,?)",(pcm,sid,n))
        db.execute("INSERT INTO vault_audio_format VALUES(?,?,?)",(sid,n,mime))
    else:
        db.execute("INSERT INTO video_assets VALUES(?,?,?,?,?,?,?)",(sid,n,sha,row["file_id"],row["file_unique"],vault,mid))
    db.execute("INSERT OR IGNORE INTO episode_events VALUES(?,?,?)",(sid,n,int(time.time())))
    import channel_sync
    channel_sync.remember_origin(db,(original or row)["chat"],(original or row)["message"],sid,kind,n)
    complete_copy(db,row)
    db.execute("UPDATE deliveries SET state='stored' WHERE archive=? AND message=? AND digest=?",(row["chat"],row["message"],sha))

def reconcile_copy(db,actor,chat,message,archive_message,download=None,probe=None):
    """Complete an uncertain copy using an independently received approved archive post."""
    from intake_ops import identifier
    from owner_controls import owner,audit
    from video_library import media_probe
    owner(actor)
    identifier(chat,message)
    identifier(chat,archive_message)
    key=(chat,message)

    def evidence():
        reservation=db.execute("SELECT * FROM intake_copy_reservations WHERE chat=? AND message=?",key).fetchone()
        if not reservation or int(time.time())-reservation["started"]<300:
            raise ValueError("Wait five minutes for an unresolved copy before reconciliation")
        vault=reservation["vault"]
        if not vault:
            raise ValueError("Legacy copy has no recorded destination")
        if (vault,archive_message)==key:
            raise ValueError("Archive evidence must come from a separate received post")
        row=db.execute("""SELECT i.*,k.kind FROM telegram_inbox i
                         JOIN vault_media_kind k USING(chat,message) WHERE i.chat=? AND i.message=?
                         AND i.state IN ('queued','paused','review')""",(vault,archive_message)).fetchone()
        expected=(reservation["story_id"],reservation["number"],vault)
        if not row or row["kind"]!=reservation["kind"] or resolve_import(db,row)[:3]!=expected:
            raise ValueError("Use a received post from the same authorized archive, episode and format")
        return reservation,row

    reservation,archive=evidence()
    try:
        sha,mime,pcm=(probe or media_probe)((download or fetch_audio)(archive["file_id"]),archive["kind"])
    except subprocess.SubprocessError:
        raise ValueError("Archive evidence media could not be decoded") from None
    if sha!=reservation["digest"] or pcm!=reservation["fingerprint"]:
        raise ValueError("Archive evidence does not match the reserved media checksums")
    with db:
        db.execute("BEGIN IMMEDIATE")
        current,confirmed=evidence()
        if tuple(current)!=tuple(reservation) or confirmed["file_id"]!=archive["file_id"]:
            raise ValueError("Archive evidence changed during verification")
        sid,n,vault=(current[k] for k in ("story_id","number","vault"))
        index_copy(db,archive,archive["kind"],sid,n,sha,mime,pcm,vault,archive_message,original=reservation)
        from intake_ops import complete_copy
        complete_copy(db,{"chat":chat,"message":message})
        db.execute("DELETE FROM intake_deferred WHERE chat=? AND message=?",(vault,archive_message))
        db.execute("DELETE FROM intake_retryable WHERE chat=? AND message=?",(vault,archive_message))
        audit(db,actor,"reconcile_vault_copy",sid,{"episode":n,"source_message":message,"archive_message":archive_message})
def tick(db):
    from intake_ops import globally_enabled,due_imports
    vault,_=config()
    if not vault or not globally_enabled(db):return
    import media_cache
    from contextlib import nullcontext
    cache=media_cache.configured()
    for row in due_imports(db):
        try:
            key=hashlib.sha256(row["file_unique"].encode()).hexdigest()
            with cache.gate(key,timeout=0) if cache else nullcontext():
                if not globally_enabled(db):return
                if cache:
                    row=next((i for i in due_imports(db) if (i["chat"],i["message"])==(row["chat"],row["message"])),None)
                    if row is None:continue
                kind=db.execute("SELECT kind FROM vault_media_kind WHERE chat=? AND message=?",(row["chat"],row["message"])).fetchone()
                if kind and kind[0]=="video":
                    from video_library import ingest
                    ingest(db,row,api,fetch_audio)
                else:process(db,row)
        except media_cache.FillInProgress:
            # The other worker owns the claim. Leave this row queued.
            continue
        except Exception as exc:
            # No exception text from network calls (may contain bot token).
            from intake_ops import failure
            failure(db,row,exc,automatic=True)
def playback(db,sid,n,sha):
    vault,_=config()
    if not vault: raise ValueError("Vault disabled")
    row=db.execute("SELECT file_id,vault_chat FROM telegram_audio WHERE story_id=? AND number=?",(sid,n)).fetchone()
    from media_controls import historical_route,visible
    if not row or not historical_route(db,sid,row["vault_chat"],vault) or not visible(db,sid,"audio",n): raise ValueError("Vault item missing or hidden")
    import media_cache
    return media_cache.playback(sha, lambda: fetch_audio(row["file_id"]))
