"""Local worker stdin protocol. No Telegram user session, phone or login codes here."""
import json
import os
import sys
import time
from contextlib import closing

import channel_sync as sync
import store
from owner_controls import owner


def handle(db,request):
    actor=request["actor"]
    owner(actor)
    now=int(time.time())
    if request["op"]=="next":
        row=db.execute("""SELECT chat,generation,cursor,ceiling FROM channel_links
             WHERE state='ready' AND actor=? AND due<=? ORDER BY due,checked,chat LIMIT 1""",(actor,now)).fetchone()
        if not row:return {}
        try:sync.active(db,sync.source(db,row["chat"]))
        except ValueError:
            with db:
                db.execute("UPDATE channel_links SET issue='Review authorization', due=? WHERE chat=?",(now+3600,row["chat"]))
            return {}
        return dict(row)
    chat=request["chat"]
    link=sync.source(db,chat)
    if not link or link["actor"]!=actor or request["generation"]!=link["generation"] or request["cursor"]!=link["cursor"]:
        raise ValueError("Stale")
    if request["op"]=="wait":
        with db:
            db.execute("UPDATE channel_links SET issue=?,due=? WHERE chat=?",
                       ("Reader waiting. Check access or rate limit.",now+max(10,min(86400,request["delay"])),chat))
        return {}
    if request["op"]!="page":raise ValueError("Invalid operation")
    items=[m for raw in request["posts"] if (m:=sync.metadata(raw))]
    sync.history_page(db,chat,link["generation"],link["cursor"],request["ceiling"],request["ids"],items,request["done"])
    return {"stored":len(items)}


if __name__=="__main__":
    try:
        if os.getenv("TSU_RELEASE_MODE")!="bot-only" or os.getenv("STORY_DB")!="/data/store.db":
            raise ValueError()
        with closing(store.connect(os.environ["STORY_DB"])) as db:
            print(json.dumps(handle(db,json.loads(sys.stdin.buffer.read(512*1024)))))
    except Exception:
        sys.exit(1)
