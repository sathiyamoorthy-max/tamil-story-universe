"""Trusted local inbox ingestion and daily SQLite backup. Never scrapes third parties."""
import os,time,json,sqlite3,logging
from pathlib import Path
from store import connect,init
from import_episode import ingest
logging.basicConfig(level=logging.INFO)
DB=Path(os.getenv("STORY_DB","data/store.db"))
ROOT=DB.parent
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
        if os.getenv("AUTHORIZED_SOURCE_ENABLED","false").lower()!="true": return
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
