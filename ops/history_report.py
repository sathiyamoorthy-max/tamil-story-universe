"""Read-only aggregate reconciliation in the verified active worker. No personal fields in output."""
from contextlib import closing
import hashlib
import json
import os
import re
import sqlite3
import sys
import time


def signature(values):
    return hashlib.sha256(json.dumps(values,separators=(",",":")).encode()).hexdigest()


def check(db,actor,request):
    """No raw text, credentials or customer IDs in the verification response."""
    import channel_sync as sync
    from owner_controls import owner
    owner(actor)
    chat=request["chat"]
    link=sync.source(db,chat)
    if not link or link["actor"]!=actor or not link["finished"] or link["issue"] or link["cursor"]!=link["ceiling"]:
        raise ValueError()
    sync.active(db,link)
    if request["op"]=="signature":
        h=hashlib.sha256()
        for row in db.execute("""SELECT mid,kind,number,issue,bytes FROM channel_inventory
                WHERE chat=? AND mid<=? ORDER BY mid DESC""",(chat,link["ceiling"])):
            h.update(signature(list(row)).encode())
        return [link["generation"],link["ceiling"],h.hexdigest()]
    if request["op"]!="page" or len(request["posts"])>100:raise ValueError()
    return [signature([row["mid"],row["kind"],row["number"],row["issue"],row["bytes"]])
            for post in request["posts"] if (row:=sync.metadata(post))]


def audit(db,actor,chat):
    import channel_sync as sync
    from owner_controls import owner
    owner(actor)
    if not sync.CHAT.fullmatch(chat):
        raise ValueError()
    db.execute("PRAGMA query_only=ON")
    db.execute("BEGIN")
    link=sync.source(db,chat)
    if not link or link["actor"]!=actor:
        raise ValueError()
    sid=sync.active(db,link)
    report={"at":int(time.time()),"last_check":link["checked"],"completed_at":link["finished"],
            "scanned_messages":link["scanned"],"cursor":link["cursor"],"ceiling":link["ceiling"],
            "review_required":int(bool(link["issue"]))}
    report["complete"]=int(bool(link["finished"] and link["cursor"]==link["ceiling"] and not link["issue"]))
    for kind in ("audio","video"):
        summary=sync.inventory(db,actor,chat,kind)
        duplicate=detected=held=latest=indexed=0
        for number, in db.execute("""SELECT number FROM channel_inventory
                WHERE chat=? AND kind=? ORDER BY number""",(chat,kind)):
            detected+=1
            if number is None:held+=1
            elif latest==number:duplicate+=1
            else:indexed+=1;latest=number
        if (detected,indexed,duplicate,held,latest,latest-indexed)!=tuple(
                summary[key] or 0 for key in ("detected","indexed","duplicates","held","latest","missing")):
            raise ValueError()
        row={key:summary[key] or 0 for key in ("detected","indexed","duplicates","missing","held","latest",
                                              "imported","playable")}
        for adapter in ("file-copy","save-pro"):
            row[adapter]=db.execute("""SELECT count(*) FROM channel_jobs j JOIN channel_origins o
                    USING(chat,sid,kind,number,mid) WHERE j.adapter=? AND j.chat=? AND j.sid=? AND j.kind=?
                    AND j.state='stored' AND j.archive_mid>0""",(adapter,chat,sid,kind)).fetchone()[0]
        row["unresolved_sends"]=db.execute("""SELECT count(*) FROM channel_jobs
                WHERE chat=? AND kind=? AND state IN ('copying','uncertain')""",(chat,kind)).fetchone()[0]
        row["customer_sends_48h"]=db.execute("""SELECT count(*) FROM native_requests n JOIN channel_origins o
            ON n.story_id=o.sid AND n.kind=o.kind AND n.episode=o.number
            WHERE o.chat=? AND o.sid=? AND o.kind=? AND n.user_id<>? AND n.message>0 AND n.state='sent'
                AND n.created>=?""",(chat,sid,kind,actor,report["at"]-172800)).fetchone()[0]
        report[kind]=row
    report["connected"]=db.execute("SELECT count(*) FROM channel_links WHERE actor=? AND state='ready'",(actor,)).fetchone()[0]
    report["waiting"]=db.execute("SELECT count(*) FROM channel_connections WHERE actor=? AND state='waiting'",(actor,)).fetchone()[0]
    report["failed"]=db.execute("SELECT count(*) FROM channel_connections WHERE actor=? AND state='failed'",(actor,)).fetchone()[0]
    return report


if __name__=="__main__":
    if (os.getenv("STORY_DB")!="/data/store.db" or os.getenv("TSU_RELEASE_MODE")!="bot-only"
            or not re.fullmatch("[0-9a-f]{40}",os.getenv("TSU_TESTED_SHA",""))):
        sys.exit(1)
    with closing(sqlite3.connect("file:/data/store.db?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        actor=int(os.environ.get("OWNER_TELEGRAM_ID") or os.environ["ADMIN_TELEGRAM_ID"])
        raw=sys.stdin.buffer.read(512*1024).decode()
        if raw.startswith("{"):
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            request=json.loads(raw)
            if actor!=request["actor"]:raise ValueError()
            print(json.dumps(check(db,actor,request)))
        else:
            print(json.dumps(audit(db,actor,raw.strip())))
