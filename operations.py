"""Read-only diagnostics and local production resource limits."""
import hashlib
import json
import os
import platform
import shutil
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def report(db,root):
    free=shutil.disk_usage(root).free
    now=int(time.time())
    backups=[p.stat().st_mtime for p in (root/"backups").glob("*.db") if p.is_file()]
    import media_monitor
    return {**media_monitor.report(root),"architecture":platform.machine(),"disk_free_mb":free//1048576,
            "backup_age_hours":int((now-max(backups))/3600) if backups else None,
            "journal":db.execute("PRAGMA journal_mode").fetchone()[0],
            "old_copies":db.execute("SELECT count(*) FROM intake_copy_reservations WHERE started<?",(now-600,)).fetchone()[0],
            "unconfirmed_deliveries":db.execute("SELECT count(*) FROM deliveries WHERE state='uncertain'").fetchone()[0],
            "pending_campaign_checks":db.execute("SELECT count(*) FROM campaigns WHERE state='uncertain'").fetchone()[0],
            "pending_web_checks":db.execute("SELECT count(*) FROM web_orders WHERE state IN ('refund_review','creating')").fetchone()[0]}


def reserve_work(root,kind,identity):
    """Count distinct workloads in IST across same-host workers and process restarts."""
    if kind not in ("chapter","image","video"):raise ValueError("Invalid production quota")
    minimum=int(os.getenv("STUDIO_MIN_FREE_MB","512"))
    cap=int(os.getenv("STUDIO_DAILY_"+kind.upper()+"_LIMIT","20"))
    if not 0<=cap<=10000 or minimum<0 or shutil.disk_usage(root).free<minimum*1048576:
        raise ValueError("Studio storage or resource limit")
    day=datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    key=hashlib.sha256(identity.encode()).hexdigest()
    with closing(sqlite3.connect(root/"usage.db",timeout=10)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS usage(day TEXT,kind TEXT,key TEXT,PRIMARY KEY(day,kind,key))")
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM usage WHERE day=? AND kind=? AND key=?",(day,kind,key)).fetchone():return
        if db.execute("SELECT COUNT(*) FROM usage WHERE day=? AND kind=?",(day,kind)).fetchone()[0]>=cap:
            raise ValueError("Daily Studio budget reached")
        db.execute("INSERT INTO usage VALUES(?,?,?)",(day,kind,key))


if __name__=="__main__":
    path=Path(os.environ["STORY_DB"]).resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        result=report(db,path.parent)
        result["quick_check"]=db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
        result["foreign_keys"]=db.execute("PRAGMA foreign_key_check").fetchone() is None
        print(json.dumps(result))
        raise SystemExit(0 if (result["quick_check"] and result["foreign_keys"] and result["disk_free_mb"]>=512 and result["media_alert"]=="ok"
            and result["backup_age_hours"] is not None and result["backup_age_hours"]<=36
            and not result["old_copies"] and not result["unconfirmed_deliveries"]) else 1)
