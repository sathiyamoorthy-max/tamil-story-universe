"""Optional owner-run Telegram MTProto reader. Only metadata crosses the worker stdin pipe."""
import asyncio
import fcntl
import getpass
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT=Path.home()/".local/state/tsu-history"
STATE=Path.home()/".local/state/tsu-same-bot"


def private(path):
    st=path.lstat()
    if path.resolve()!=path or st.st_uid!=os.getuid() or st.st_mode & 0o077:
        raise ValueError("Unsafe permissions")


def bridge(actor,op,**request):
    private(STATE/"active.json")
    record=json.loads((STATE/"active.json").read_text())
    cid=record["ids"]["worker"]
    if not re.fullmatch("[0-9a-f]{64}",cid) or (STATE/"transition.json").exists():raise RuntimeError()
    # Worker is pinned by the release controller. No user session is mounted in Docker.
    data=json.dumps(dict(request,actor=actor,op=op),ensure_ascii=False).encode()
    reply=subprocess.run(["docker","--host=unix:///var/run/docker.sock","exec","-i","--user=10001",
                          cid,"python","-B","history_bridge.py"],input=data,capture_output=True,
                         timeout=35,check=True)
    return json.loads(reply.stdout)


def post(message):
    file=message.file
    if not file or not message.document:return None
    mime=file.mime_type or ""
    if not mime.startswith(("audio/","video/")) and not (file.name or "").lower().endswith((".mp4",".mp3",".m4a")):
        return None
    return {"message_id":message.id,"caption":(message.message or "")[:512],
            "has_protected_content":bool(getattr(message,"noforwards",False)),
            "document":{"file_name":(file.name or "")[:250],"title":(file.title or "")[:160],
                        "mime_type":mime[:64],"duration":int(file.duration or 0),"file_size":file.size}}


async def scan(client,entity,job):
    if getattr(entity,"noforwards",False) or not getattr(entity,"broadcast",False) or "-100"+str(entity.id)!=job["chat"]:
        raise ValueError("Channel protected or not accessible")
    cursor=job["cursor"]
    ceiling=job["ceiling"]
    if cursor>=ceiling:
        latest=await client.get_messages(entity,limit=1)
        if not latest or latest[0].id<cursor:
            raise ValueError("History unavailable or source changed")
        ceiling=latest[0].id
    rows=[]
    if ceiling>cursor:
        async for message in client.iter_messages(entity,reverse=True,min_id=cursor,max_id=ceiling+1,limit=100):
            # A fresh reverse iterator can overlap the previous checkpoint, especially
            # on a short final page. Never submit old IDs or advance on an empty page.
            if message.id<=cursor:continue
            if message.id>ceiling or (rows and message.id<=rows[-1].id):
                raise ValueError("Unordered history")
            rows.append(message)
        if not rows:raise ValueError("Incomplete history")
    ids=[m.id for m in rows]
    return dict(job,ceiling=ceiling,ids=ids,posts=[p for m in rows if (p:=post(m))],
                done=not ids or ids[-1]==ceiling)


async def read(client,actor):
    from telethon.errors import FloodWaitError
    from telethon.tl.types import PeerChannel
    refreshed=False
    while True:
        job=bridge(actor,"next")
        if not job:
            await asyncio.sleep(20)
            continue
        try:
            peer=PeerChannel(int(job["chat"][4:]))
            try:entity=await client.get_entity(peer)
            except ValueError:
                if refreshed:raise
                # Populate the account's own access hashes once, no join or history download.
                async for _ in client.iter_dialogs(limit=500):pass
                refreshed=True
                entity=await client.get_entity(peer)
            page=await scan(client,entity,job)
        except FloodWaitError as exc:
            bridge(actor,"wait",**job,delay=exc.seconds+2)
            await asyncio.sleep(exc.seconds+2)
        except Exception:
            bridge(actor,"wait",**job,delay=900)
            await asyncio.sleep(5)
        else:
            bridge(actor,"page",**page)
            await asyncio.sleep(2)


async def main():
    from telethon import TelegramClient
    config=ROOT/"application.json"
    session=ROOT/"owner.session"
    setup=sys.argv[1:]==["--login"]
    if not setup and sys.argv[1:]!=["--run"]:raise ValueError()
    if setup and not config.exists():
        if not sys.stdin.isatty():raise ValueError()
        app=int(getpass.getpass("Telegram API ID > "))
        key=getpass.getpass("Telegram API hash > ")
        if app<=0 or not re.fullmatch("[0-9a-fA-F]{32}",key):raise ValueError()
        with config.open("x") as f:json.dump([app,key],f)
    private(config)
    if session.exists() or session.is_symlink():private(session)
    elif not setup:raise ValueError()
    app,key=json.loads(config.read_text())
    client=TelegramClient(str(session),app,key,receive_updates=False,flood_sleep_threshold=0,
                          request_retries=1,connection_retries=2)
    try:
        if setup:
            if not sys.stdin.isatty():raise ValueError()
            await client.start(phone=lambda:getpass.getpass("Owner phone with country code > "),
                               code_callback=lambda:getpass.getpass("Local login code > "),
                               password=lambda:getpass.getpass("Telegram 2FA > "))
        else:await client.connect()
        if not await client.is_user_authorized():raise PermissionError()
        me=await client.get_me()
        if not me or me.bot:raise PermissionError()
        bridge(me.id,"next")  # The app must independently recognize this owner.
        if setup:
            print("Owner verified. No files downloaded.")
        else:await read(client,me.id)
    finally:await client.disconnect()


if __name__=="__main__":
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    try:
        ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
        private(ROOT)
        with (ROOT/"reader.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            asyncio.run(main())
    except Exception:
        sys.exit("History reader held. Check owner session, channel access and active worker locally.")
