"""Generic opt-in signed HTTPS publisher feed.
Only an authorized publisher can supply this contract and signing key.
No scraping, third-party account login, paywall bypass or automatic rights approval.
"""
import hashlib,json,os,re,time,tempfile,logging,urllib.request,urllib.parse
from pathlib import Path
from source_trust import verify_manifest
from import_episode import ingest
from genres import classify
from local_assistant import remember_description
LOG=logging.getLogger(__name__)
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError("Publisher redirect rejected")
def host_of(url):
    if not isinstance(url,str):raise ValueError("Invalid publisher URL")
    u=urllib.parse.urlsplit(url)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.fragment or u.port not in (None,443):raise ValueError("Publisher HTTPS URL required")
    return u.hostname
def fetch(url,host,token,cap,timeout=60):
    if host_of(url)!=host:raise ValueError("Unexpected publisher host")
    req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token} if token else {})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=timeout) as r:
        data=r.read(cap+1)
    if len(data)>cap:raise ValueError("Publisher response too large")
    return data
def story_id(publisher,external_id):
    if not isinstance(publisher,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",publisher):raise ValueError("Invalid publisher ID")
    if not isinstance(external_id,str) or not 1<=len(external_id)<=200:raise ValueError("Invalid external story ID")
    return "pub-"+hashlib.sha256((publisher+"\0"+external_id).encode()).hexdigest()[:32]
def validate_catalogue(publisher,records):
    if not isinstance(records,list) or len(records)>10000:raise ValueError("Invalid catalogue")
    prepared=[];seen=set();total=0
    for r in records:
        sid=story_id(publisher,r["external_id"])
        if sid in seen:raise ValueError("Duplicate publisher story ID")
        seen.add(sid)
        title=r["title"];kind=r["kind"];plan=r["plan"];price=r["price"]
        if not isinstance(title,str) or not 1<=len(title.strip())<=200 or kind not in ("human","ai","unknown") or plan not in ("monthly","lifetime") or type(price)!=int or not 0<=price<=1000000:raise ValueError("Invalid catalogue record")
        expected=r.get("expected_episodes",[])
        if not isinstance(expected,list) or len(expected)>100000 or any(type(n)!=int or not 1<=n<=1000000 for n in expected):raise ValueError("Invalid episode index")
        total+=len(expected)
        if total>200000:raise ValueError("Feed episode index too large")
        for field in ("author","studio","genre"):
            if r.get(field) is not None and (not isinstance(r[field],str) or len(r[field])>200):raise ValueError("Invalid metadata")
        prepared.append((sid,title.strip(),kind,plan,price,r.get("author"),r.get("studio"),r.get("genre") or classify(r.get("description")),expected,r.get("description")))
    return prepared
def apply(db,feed,publisher,key,host,token,media_root,download=None,limit=10,now=None):
    now=int(time.time()) if now is None else now
    if not isinstance(feed,dict):raise ValueError("Invalid signed feed")
    verify_manifest(feed,key,True)
    if feed.get("publisher")!=publisher or type(feed.get("generated_at"))!=int or not now-86400<=feed["generated_at"]<=now+300:raise ValueError("Invalid publisher or stale feed")
    records=validate_catalogue(publisher,feed.get("catalogue"))
    episodes=feed.get("episodes",[])
    if not isinstance(episodes,list) or len(episodes)>10000:raise ValueError("Invalid episode list")
    db.execute("""CREATE TABLE IF NOT EXISTS publisher_import_log(story_id TEXT,number INTEGER,digest TEXT,state TEXT,attempts INTEGER,next_retry INTEGER,PRIMARY KEY(story_id,number,digest))""")
    with db:
        for sid,title,kind,plan,price,author,studio,genre,expected,description in records:
            db.execute("""INSERT INTO stories(id,title,kind,plan,price,author,studio,genre) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,author=COALESCE(excluded.author,stories.author),studio=COALESCE(excluded.studio,stories.studio),genre=COALESCE(stories.genre,excluded.genre)""",(sid,title,kind,plan,price,author,studio,genre))
            remember_description(db,sid,description)
            db.executemany("INSERT OR IGNORE INTO expected_episodes VALUES(?,?)",((sid,n) for n in expected))
    attempts=0
    for item in episodes:
        if attempts>=limit:break
        if not isinstance(item,dict):continue
        try:
            m=item["manifest"];verify_manifest(m,key,True)
            sid=story_id(publisher,item["external_id"]);n=m["episode"];sha=m["sha256"];url=item["audio_url"]
            if m.get("story_id")!=sid or m.get("authorized") is not True or type(n)!=int or not 1<=n<=1000000 or not isinstance(sha,str) or not re.fullmatch("[a-f0-9]{64}",sha) or host_of(url)!=host:raise ValueError("Invalid signed episode")
        except (ValueError,KeyError,TypeError):continue
        if not db.execute("SELECT 1 FROM stories WHERE id=? AND licensed=1",(sid,)).fetchone():continue
        existing=db.execute("SELECT digest FROM episodes WHERE story_id=? AND number=?",(sid,n)).fetchone()
        if existing:
            if existing[0]!=sha:
                with db:db.execute("INSERT OR IGNORE INTO publisher_import_log VALUES(?,?,?,'quarantine',0,0)",(sid,n,sha))
            continue
        row=db.execute("SELECT state,attempts,next_retry FROM publisher_import_log WHERE story_id=? AND number=? AND digest=?",(sid,n,sha)).fetchone()
        if row and (row[0] in ("done","quarantine") or row[2]>now):continue
        count=(row[1] if row else 0)+1;attempts+=1
        state="done";retry=0
        try:
            data=(download or fetch)(url,host,token,64*1024*1024)
            if hashlib.sha256(data).hexdigest()!=sha:raise ValueError("Download digest mismatch")
            with tempfile.NamedTemporaryFile(suffix=".mp3") as tmp:
                tmp.write(data);tmp.flush()
                ingest(db,m,tmp.name,media_root)
        except (OSError,TimeoutError) as exc:
            state="retry" if count<5 else "quarantine";retry=now+min(86400,60*2**count)
            LOG.warning("Publisher transfer failed: %s",type(exc).__name__)
        except Exception as exc:
            state="quarantine"
            LOG.warning("Publisher episode held: %s",type(exc).__name__)
        with db:
            db.execute("INSERT INTO publisher_import_log VALUES(?,?,?,?,?,?) ON CONFLICT(story_id,number,digest) DO UPDATE SET state=excluded.state,attempts=excluded.attempts,next_retry=excluded.next_retry",(sid,n,sha,state,count,retry))
    return {"catalogue":len(records),"attempted":attempts}
def tick(db,root):
    from media_cache import telegram_only
    if telegram_only():
        raise ValueError("Permanent media copies disabled by Telegram-only storage")
    if os.getenv("PUBLISHER_SYNC_ENABLED","false")!="true" or os.getenv("AUTHORIZED_SOURCE_ENABLED","false")!="true":return
    url=os.environ["PUBLISHER_FEED_URL"];publisher=os.environ["PUBLISHER_ID"];key=os.environ["SOURCE_MANIFEST_KEY"]
    host=host_of(url);token=os.getenv("PUBLISHER_FEED_TOKEN","")
    db.execute("CREATE TABLE IF NOT EXISTS publisher_sync_clock(publisher TEXT PRIMARY KEY,last_attempt INTEGER)")
    now=int(time.time())
    with db:
        row=db.execute("SELECT last_attempt FROM publisher_sync_clock WHERE publisher=?",(publisher,)).fetchone()
        if row and row[0]>now-900:return
        db.execute("INSERT INTO publisher_sync_clock VALUES(?,?) ON CONFLICT(publisher) DO UPDATE SET last_attempt=excluded.last_attempt",(publisher,now))
    feed=json.loads(fetch(url,host,token,16*1024*1024))
    apply(db,feed,publisher,key,host,token,os.getenv("MEDIA_ROOT",str(Path(root)/"media")),now=now)
