"""Executed only by compose_history in the verified worker. No data changes or polling."""
from contextlib import closing
import json
import os
import sqlite3
import sys

import channel_sync as sync
import media_controls
import telegram_vault as vault


def probe(stats,db,actor,chat,online):
    result=stats.audit(db,actor,chat)
    source=sync.source(db,chat)
    target=sync.destination(db,chat,source["sid"])
    for kind in ("audio","video"):
        result[kind]["gaps"]=sync.inventory(db,actor,chat,kind)["gaps"]
        result[kind]["repeats"]=[str(n) for n, in db.execute("""SELECT number FROM channel_inventory
            WHERE chat=? AND kind=? AND number IS NOT NULL GROUP BY number
            HAVING count(*)>1 ORDER BY number LIMIT 8""",(chat,kind))]
    db.rollback()  # Release the read snapshot before any Telegram request.
    if online:
        def call(method,**params):
            if method not in ("getChat","getChatMember","getMe","getWebhookInfo"):raise ValueError()
            return vault.api(method,**params)
        me=call("getMe")
        if (me.get("is_bot") is not True or me["username"].casefold()!="tamilstoryuniversebot" or
                str(me["id"])!=os.environ["TELEGRAM_BOT_TOKEN"].partition(":")[0]
                or call("getWebhookInfo")["url"]!=""):
            raise ValueError()
        sync.verify_channel(chat,call)
        media_controls.verify_private(target,call)
    return result


if __name__=="__main__":
    payload=json.load(sys.stdin)
    actor=int(os.environ.get("OWNER_TELEGRAM_ID") or os.environ["ADMIN_TELEGRAM_ID"])
    with closing(sqlite3.connect("file:/data/store.db?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        print(json.dumps(probe(stats,db,actor,payload["chat"],payload["online"])))
