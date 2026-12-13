"""Owner-triggered comparison against reverse chronological MTProto history. No file downloads."""
import asyncio
import contextlib
import fcntl
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import runpy
import signal
import subprocess
import sys


async def compare(client,peer,post,worker):
    if not peer.broadcast or getattr(peer,"noforwards",False):
        raise PermissionError()
    before=worker("signature")
    ceiling=before[1]
    latest=await client.get_messages(peer,limit=1)
    if not latest or latest[0].id!=ceiling:
        raise ValueError("History has changed or is unavailable")
    result=hashlib.sha256()
    last=ceiling+1
    count=media=0
    batch=[]

    def submit():
        if not batch:return 0
        values=worker("page",posts=batch)
        for value in values:
            if not re.fullmatch("[a-f0-9]{64}",value):
                raise ValueError()
            result.update(value.encode())
        batch.clear()
        return len(values)

    # Deliberately opposite direction from the resumable forward scanner.
    async for msg in client.iter_messages(peer,limit=None,max_id=ceiling+1,reverse=False,wait_time=2):
        if not 0<msg.id<last or (not count and msg.id!=ceiling):
            raise ValueError()
        last=msg.id
        count+=1
        if item:=post(msg):
            batch.append(item)
        if len(batch)>=100:
            media+=submit()
            print("Telegram messages checked",count,flush=True)
    media+=submit()
    latest=await client.get_messages(peer,limit=1)
    if not count or not latest or latest[0].id!=ceiling or worker("signature")!=before:
        raise ValueError("Unstable comparison")
    if result.hexdigest()!=before[2]:
        raise ValueError("Inventory mismatch")
    return count,media


async def run(reader,cid,chat):
    from telethon import TelegramClient
    from telethon.tl.types import PeerChannel
    root=reader["ROOT"]
    for path in (root,root/"application.json",root/"owner.session"):
        reader["private"](path)
    app,key=json.loads((root/"application.json").read_text())
    client=TelegramClient(str(root/"owner.session"),app,key,receive_updates=False,
                          flood_sleep_threshold=0,request_retries=1,connection_retries=2)
    code=Path(__file__).with_name("history_report.py").read_text()
    try:
        await client.connect()
        if not await client.is_user_authorized():raise PermissionError()
        me=await client.get_me()
        if not me or me.bot:raise PermissionError()
        def worker(op,**args):
            payload=json.dumps(dict(actor=me.id,chat=chat,op=op,**args),ensure_ascii=False).encode()
            if len(payload)>=512*1024:raise ValueError()
            return json.loads(subprocess.run(["docker","--host=unix:///var/run/docker.sock",
                "exec","-i","--user=10001",cid,"python","-B","-c",code],
                input=payload,capture_output=True,timeout=45,check=True).stdout)
        worker("signature")  # Require the configured owner, current rights and completed scan first.
        peer=await client.get_entity(PeerChannel(int(chat[4:])))
        if "-100"+str(peer.id)!=chat:raise PermissionError()
        return await compare(client,peer,reader["post"],worker)
    finally:
        await client.disconnect()


@contextlib.contextmanager
def paused():
    def service(action):
        subprocess.run(["systemctl","--user",action,"tsu-history.service"],check=True,timeout=50)
    try:
        service("stop")
        yield
    finally:
        service("start")


if __name__=="__main__":
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    def interrupted(*_):raise KeyboardInterrupt()
    for sig in (signal.SIGHUP,signal.SIGTERM):signal.signal(sig,interrupted)
    try:
        reader=runpy.run_path(sys.argv[1])
        cid=sys.argv[2]
        chat=input("முழுமையாகப் பட்டியலிட்ட சேனல் -100… ID > ").strip()
        if not re.fullmatch("-100[1-9][0-9]{0,12}",chat) or not re.fullmatch("[0-9a-f]{64}",cid):
            raise ValueError()
        print("Reader மட்டும் தற்காலிகமாக நிறுத்தப்படும். Bot தொடர்ந்து இயங்கும்.")
        if input("உரிமம் உள்ள இந்தச் சேனலை ஒப்பிட RECOUNT > ").strip()!="RECOUNT":sys.exit(0)
        with paused(),(reader["ROOT"]/"reader.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            count,media=asyncio.run(run(reader,cid,chat))
        print("Matching Telegram metadata at checkpoint. Messages",count,"media",media)
        if not media:sys.exit("HOLD No recognized media. Check channel access and formats.")
    except (Exception,KeyboardInterrupt):
        sys.exit("HOLD Check reader service, access, rate limits and scan completion. Sync again if the source changed.")
