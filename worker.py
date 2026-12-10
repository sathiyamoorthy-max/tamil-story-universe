"""Trusted local inbox ingestion and daily SQLite backup. Never scrapes third parties."""
import os,time,json,sqlite3,logging,hashlib,urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from store import connect,init
from import_episode import ingest
logging.basicConfig(level=logging.INFO)
DB=Path(os.getenv("STORY_DB","data/store.db"))
ROOT=DB.parent
def import_catalogue(db, source):
    """Trusted operator metadata only. Never auto-grant distribution rights."""
    if not source.is_file() or source.is_symlink(): return
    data=json.loads(source.read_text())
    if not isinstance(data,list): raise ValueError("Catalogue must be a list")
    with db:
        for s in data:
            title=s["title"].strip()
            if not title or len(title)>200 or s["kind"] not in ("human","ai","unknown") or s["plan"] not in ("monthly","lifetime") or type(s["price"]) is not int or s["price"]<0:
                raise ValueError("Invalid catalogue record")
            sid=hashlib.sha256(title.casefold().encode()).hexdigest()[:20]
            db.execute("INSERT INTO stories(id,title,kind,plan,price,author,studio,genre) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET author=excluded.author,studio=excluded.studio,genre=excluded.genre",(sid,title,s["kind"],s["plan"],s["price"],s.get("author"),s.get("studio"),s.get("genre")))
def promotion(db):
    if os.getenv("AUTO_MARKETING_ENABLED","false").lower()!="true": return
    token=os.getenv("TELEGRAM_BOT_TOKEN");channel=os.getenv("PUBLIC_CHANNEL")
    if not token or not channel: return
    now=datetime.now(ZoneInfo("Asia/Kolkata"))
    if now.hour!=19: return
    rows=db.execute("SELECT DISTINCT s.title,s.price FROM stories s JOIN episodes e ON e.story_id=s.id WHERE s.licensed=1 ORDER BY s.title LIMIT 8").fetchall()
    if not rows: return
    db.execute("CREATE TABLE IF NOT EXISTS promotion_log(day TEXT PRIMARY KEY)")
    with db:
        claimed=db.execute("INSERT OR IGNORE INTO promotion_log VALUES(?)",(now.date().isoformat(),)).rowcount
    if not claimed: return
    text="Tamil Story Universe — available stories\n"+"\n".join(r["title"]+" • ₹"+str(r["price"])+" reference price" for r in rows)+"\nPurchase via our Telegram bot; final payment price in Stars."
    req=urllib.request.Request("https://api.telegram.org/bot"+token+"/sendMessage",data=json.dumps({"chat_id":channel,"text":text}).encode(),headers={"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=15) as response:
            if not json.load(response).get("ok"): raise RuntimeError("Promotion rejected")
    except Exception: logging.warning("Promotion not confirmed; check channel before retry")
def tick():
    inbox=ROOT/"inbox";inbox.mkdir(exist_ok=True)
    backups=ROOT/"backups";backups.mkdir(exist_ok=True)
    day=time.strftime("%Y-%m-%d",time.gmtime())
    dest=backups/(day+".db")
    with connect(DB) as db:
        init(db)
        if not dest.exists():
            tmp=backups/(day+".tmp")
            with sqlite3.connect(tmp) as target: db.backup(target)
            os.replace(tmp,dest)
            for old in sorted(backups.glob("*.db"))[:-14]: old.unlink()
        promotion(db)
        if os.getenv("AUTHORIZED_SOURCE_ENABLED","false").lower()!="true": return
        import_catalogue(db,ROOT/"authorized_catalogue.json")
        for manifest in sorted(inbox.glob("*.json")):
            try:
                if manifest.is_symlink(): raise ValueError("symlink")
                audio=manifest.with_suffix(".mp3")
                if not audio.is_file() or audio.is_symlink(): continue
                m=json.loads(manifest.read_text())
                existing=db.execute("SELECT digest FROM episodes WHERE story_id=? AND number=?",(m["story_id"],m["episode"])).fetchone()
                if not existing or existing["digest"]!=m["sha256"]:
                    ingest(db,m,audio,os.getenv("MEDIA_ROOT",str(ROOT/"media")))
                manifest.rename(manifest.with_suffix(".done"))
            except Exception:
                logging.exception("Episode rejected: %s",manifest.name)
                manifest.rename(manifest.with_suffix(".rejected"))
if __name__=="__main__":
    ROOT.mkdir(parents=True,exist_ok=True)
    while True:
        try: tick()
        except Exception: logging.exception("Worker failure")
        time.sleep(60)
