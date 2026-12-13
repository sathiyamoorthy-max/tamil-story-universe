"""Trusted local inbox ingestion and daily SQLite backup. Never scrapes third parties."""
import gateway,media_cache,shutil
import os,time,json,sqlite3,logging,hashlib,urllib.request,tempfile
from contextlib import closing
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from store import connect,init,allowed
from import_episode import ingest
from source_trust import verify_manifest
from genres import classify
from subscriber_channel import revoke_expired,reminders,telegram_call
from meta_marketing import tick as meta_tick
from publisher_sync import tick as publisher_tick
from local_assistant import remember_description,genre_tick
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
            db.execute("INSERT INTO stories(id,title,kind,plan,price,author,studio,genre) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET author=COALESCE(excluded.author,stories.author),studio=COALESCE(excluded.studio,stories.studio),genre=COALESCE(stories.genre,excluded.genre)",(sid,title,s["kind"],s["plan"],s["price"],s.get("author"),s.get("studio"),s.get("genre") or classify(s.get("description"))))
            remember_description(db,sid,s.get("description"))
            expected=s.get("expected_episodes",[])
            if not isinstance(expected,list) or len(expected)>100000 or any(type(n)!=int or not 0<n<=1000000 for n in expected): raise ValueError("Invalid expected episodes")
            db.executemany("INSERT OR IGNORE INTO expected_episodes VALUES(?,?)",((sid,n) for n in expected))
def notify(db):
    # Explicit opt-in, active access, new events only. At-most-once attempts.
    if os.getenv("EPISODE_NOTICES_ENABLED","false").lower()!="true": return
    token=os.getenv("TELEGRAM_BOT_TOKEN")
    if not token: return
    rows=db.execute("""SELECT DISTINCT n.user_id,e.story_id,e.number,s.title FROM episode_events e
        JOIN stories s ON s.id=e.story_id AND s.licensed=1
        JOIN notification_preferences n ON n.enabled=1 AND e.created>=n.since
        JOIN grants g ON g.user_id=n.user_id AND (g.story_id=e.story_id OR g.story_id='*' OR EXISTS(SELECT 1 FROM media_scopes m WHERE m.scope=g.story_id AND m.sid=e.story_id) OR EXISTS(SELECT 1 FROM combo_grant_items i WHERE i.charge=g.charge AND i.story_id=e.story_id))
          AND g.revoked=0 AND (g.expires IS NULL OR g.expires>?)
        LEFT JOIN episode_notices x ON x.user_id=n.user_id AND x.story_id=e.story_id AND x.number=e.number
        WHERE x.user_id IS NULL AND n.user_id<4503599627370496
          AND NOT EXISTS(SELECT 1 FROM story_controls c WHERE c.story_id=e.story_id AND (c.archived=1 OR c.playback=0))
          AND (EXISTS(SELECT 1 FROM visible_audio a WHERE a.story_id=e.story_id AND a.number=e.number)
               OR EXISTS(SELECT 1 FROM visible_video v WHERE v.story_id=e.story_id AND v.number=e.number))
        ORDER BY e.created LIMIT 50""",(int(time.time()),)).fetchall()
    for row in rows:
        uid,sid,num=row["user_id"],row["story_id"],row["number"]
        from media_passes import state
        if not any(db.execute("SELECT 1 FROM visible_"+kind+" WHERE story_id=? AND number=?",(sid,num)).fetchone()
                   and state(db,uid,sid,kind,num)["allowed"] for kind in ("audio","video")):continue
        with db:
            claimed=db.execute("INSERT OR IGNORE INTO episode_notices VALUES(?,?,?)",(uid,sid,num)).rowcount
        if not claimed: continue
        req=urllib.request.Request(gateway.base()+"/bot"+token+"/sendMessage",data=json.dumps({"chat_id":uid,"text":row["title"]+" — new episode "+str(num)+" is available in your library."}).encode(),headers={"Content-Type":"application/json"})
        try:
            with gateway.request(req,timeout=10) as r:
                if not json.load(r).get("ok"): raise RuntimeError("Rejected")
        except Exception: logging.warning("Notice delivery not confirmed")
        time.sleep(.1)

def promotion(db):
    if os.getenv("AUTO_MARKETING_ENABLED","false").lower()!="true": return
    from owner_controls import payments_open
    from telegram_panels import enabled
    if not enabled(db,"marketing") or not payments_open(db,os.getenv("LIVE_PAYMENTS_ENABLED","false").lower()=="true"):
        return
    token=os.getenv("TELEGRAM_BOT_TOKEN");channel=os.getenv("PUBLIC_CHANNEL")
    if not token or not channel: return
    now=datetime.now(ZoneInfo("Asia/Kolkata"))
    if now.hour!=19: return
    rows=db.execute("SELECT DISTINCT s.title,s.price FROM stories s JOIN visible_audio e ON e.story_id=s.id LEFT JOIN story_controls c ON c.story_id=s.id WHERE s.licensed=1 AND COALESCE(c.archived,0)=0 AND COALESCE(c.playback,1)=1 AND COALESCE(c.sales,1)=1 ORDER BY s.title LIMIT 8").fetchall()
    if not rows: return
    db.execute("CREATE TABLE IF NOT EXISTS promotion_log(day TEXT PRIMARY KEY)")
    with db:
        claimed=db.execute("INSERT OR IGNORE INTO promotion_log VALUES(?)",(now.date().isoformat(),)).rowcount
    if not claimed: return
    text="Tamil Story Universe — available stories\n"+"\n".join(r["title"]+" • ₹"+str(r["price"])+" reference price" for r in rows)+"\nPurchase via our Telegram bot; final payment price in Stars."
    req=urllib.request.Request(gateway.base()+"/bot"+token+"/sendMessage",data=json.dumps({"chat_id":channel,"text":text}).encode(),headers={"Content-Type":"application/json"})
    try:
        with gateway.request(req,timeout=15) as response:
            if not json.load(response).get("ok"): raise RuntimeError("Promotion rejected")
    except Exception: logging.warning("Promotion not confirmed; check channel before retry")
def tick():
    from telegram_vault import tick as vault_tick
    inbox=ROOT/"inbox";inbox.mkdir(exist_ok=True)
    backups=ROOT/"backups";backups.mkdir(exist_ok=True)
    day=time.strftime("%Y-%m-%d",time.gmtime())
    dest=backups/(day+".db")
    with closing(connect(DB)) as db:
        init(db)
        import manual_upi
        manual_upi.maintain(db)
        import dealers,upstream_watch
        from telegram_vault import api
        for task in (dealers.tick,upstream_watch.tick):
            try:task(db)
            except Exception:logging.warning("Integration check held (%s)",task.__module__)
        try:dealers.notify(db,api)
        except Exception:logging.warning("Owner alert not confirmed")
        keep = int(os.getenv("DAILY_BACKUPS","14"))
        if not 1 <= keep <= 30:
            raise ValueError("Invalid daily backup retention")
        floor = int(os.getenv("DATA_MIN_FREE_MB","0")) * gateway.MIB
        if not dest.exists() and floor and shutil.disk_usage(backups).free < floor + DB.stat().st_size:
            logging.warning("Daily backup deferred due to disk pressure")
        elif not dest.exists():
            fd,name=tempfile.mkstemp(prefix=".daily-",suffix=".tmp",dir=backups)
            os.close(fd)
            tmp=Path(name)
            try:
                with closing(sqlite3.connect(tmp)) as target:db.backup(target)
                try:os.link(tmp,dest)
                except FileExistsError:pass
            finally:tmp.unlink(missing_ok=True)
            for old in sorted(backups.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].db"))[:-keep]:old.unlink(missing_ok=True)
        try:
            import delivery
            delivery.tick(db)
        except Exception:logging.warning("Bridge configuration held")
        try:
            import provider_hub
            provider_hub.repair_next(db)
        except Exception:logging.warning("Reference repair held")
        try:
            import channel_sync
            channel_sync.tick(db)
        except Exception:
            db.rollback()
            logging.warning("Channel sync held")
        try: vault_tick(db)
        except Exception: logging.warning("Telegram vault configuration held")
        try:
            from intake_ops import digest
            from telegram_vault import api
            digest(db,api)
        except Exception: logging.warning("Owner intake report delivery not confirmed")
        try:
            import campaigns
            campaigns.tick(db)
        except Exception:logging.warning("Campaign held")
        try:
            import webshop
            webshop.tick(db)
        except Exception:logging.warning("Website provider reconciliation held")
        promotion(db)
        try: meta_tick(db,ROOT)
        except Exception: logging.warning("Meta marketing configuration failed")
        notify(db)
        if os.getenv("TELEGRAM_BOT_TOKEN"):
            revoke_expired(db,telegram_call)
            reminders(db,telegram_call)
        if media_cache.telegram_only():return
        if os.getenv("AUTHORIZED_SOURCE_ENABLED","false").lower()!="true": return
        try: publisher_tick(db,ROOT)
        except Exception as exc: logging.warning("Publisher sync held: %s",type(exc).__name__)
        import_catalogue(db,ROOT/"authorized_catalogue.json")
        try:genre_tick(db)
        except Exception:logging.warning("Local genre processing held")
        for manifest in sorted(inbox.glob("*.json")):
            try:
                if manifest.is_symlink(): raise ValueError("symlink")
                audio=manifest.with_suffix(".mp3")
                if not audio.is_file() or audio.is_symlink(): continue
                m=json.loads(manifest.read_text())
                verify_manifest(m,os.getenv("SOURCE_MANIFEST_KEY",""),os.getenv("REQUIRE_SIGNED_MANIFESTS","true").lower()=="true")
                existing=db.execute("SELECT digest FROM episodes WHERE story_id=? AND number=?",(m["story_id"],m["episode"])).fetchone()
                if not existing or existing["digest"]!=m["sha256"]:
                    ingest(db,m,audio,os.getenv("MEDIA_ROOT",str(ROOT/"media")))
                manifest.rename(manifest.with_suffix(".done"))
            except Exception:
                logging.exception("Episode rejected: %s",manifest.name)
                manifest.rename(manifest.with_suffix(".rejected"))
if __name__=="__main__":
    import bot_heartbeat
    ROOT.mkdir(parents=True,exist_ok=True)
    import media_monitor,threading
    with closing(connect(DB)) as db:
        init(db)
    threading.Thread(target=media_monitor.run,args=(DB,),daemon=True).start()
    bot_heartbeat.reset("worker")
    while True:
        try:
            tick()
            bot_heartbeat.mark(service="worker")
        except Exception: logging.exception("Worker failure")
        time.sleep(60)
