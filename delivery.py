"""Private drop bridge for authorized, unprotected originals exported by providers.
The original bot never needs the main bot token. Only the main worker uploads.
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

import gateway
from source_trust import canonical, verify_manifest


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS deliveries(
      sid TEXT REFERENCES stories(id), kind TEXT, episode INTEGER,
      digest TEXT UNIQUE, source TEXT, archive TEXT, message INTEGER,
      state TEXT, started INTEGER, PRIMARY KEY(sid,kind,episode));
    CREATE UNIQUE INDEX IF NOT EXISTS delivery_message ON deliveries(archive,message);
    """)


def export(root, source, alias, first, files, key, rights):
    if not re.fullmatch(r"-100[0-9]+",source) or len(key)<32 or not rights.strip() or not 1<=len(files)<=100:
        raise ValueError("Invalid source, signing key, range or rights")
    directory = root / source
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    for number, file in enumerate(files, first):
        suffix=file.suffix.lower()
        if suffix not in (".mp3",".m4a",".mp4") or not 1<=number<=999999:
            raise ValueError("Invalid episode or format")
        with tempfile.NamedTemporaryFile(dir=directory,delete=False) as out:
            with file.open("rb") as src:
                shutil.copyfileobj(src,out,1024*1024)
        tmp=Path(out.name)
        sha=gateway.digest(tmp)
        name=sha+suffix
        tmp.replace(directory/name)
        item=dict(source=source,alias=alias,episode=number,file=name,authorized=True,
                  protected=False,rights=rights,created=int(time.time()))
        item["signature"]=hmac.new(key.encode(),canonical(item),hashlib.sha256).hexdigest()
        with tempfile.NamedTemporaryFile(dir=directory,delete=False) as f:
            f.write(json.dumps(item,ensure_ascii=False).encode())
        Path(f.name).replace(directory/(sha+".json"))


def deliver(db, manifest, key, call, now):
    from telegram_vault import config,source_config,parse,story_routes,enqueue
    from intake_ops import enabled,globally_enabled
    from media_controls import verify_private
    from video_library import media_probe
    if manifest.is_symlink() or manifest.stat().st_size>8192:
        raise ValueError("Invalid manifest")
    item=json.loads(manifest.read_text())
    verify_manifest(item,key)
    source=manifest.parent.name
    n=item["episode"]
    name=item["file"]
    if (item.get("source")!=source or item.get("authorized") is not True or item.get("protected") is not False
            or not isinstance(item.get("rights"),str) or not item["rights"].strip()
            or type(n)!=int or not 1<=n<=999999 or type(item.get("created"))!=int
            or not now-7*86400<=item["created"]<=now+300 or not isinstance(item["alias"],str)
            or not re.fullmatch(r"[a-f0-9]{64}\.(mp3|m4a|mp4)",name)):
        raise ValueError("Unapproved delivery")
    path=manifest.parent/name
    kind="video" if name.endswith(".mp4") else "audio"
    sha=path.stem
    caption=f"{item['alias']} Episode {n}"

    def route():
        entry=source_config(source,db)
        if not entry or not globally_enabled(db):
            return None
        sid,num=parse(caption,entry["aliases"])
        target=story_routes(config()[0],db).get(sid)
        if not target or not db.execute("SELECT 1 FROM managed_vault_routes WHERE chat=? AND story_id=?",(target,sid)).fetchone() or source==target or num!=n or not enabled(db,sid):
            return None
        if not db.execute("""SELECT 1 FROM stories s JOIN series_rights r ON r.story_id=s.id
                LEFT JOIN story_controls c ON c.story_id=s.id WHERE s.id=? AND licensed=1
                AND COALESCE(c.archived,0)=0""",(sid,)).fetchone():
            return None
        table="episodes" if kind=="audio" else "video_assets"
        if db.execute(f"SELECT 1 FROM {table} WHERE (story_id=? AND number=?) OR digest=?",(sid,n,sha)).fetchone():
            return None
        if db.execute("SELECT 1 FROM deliveries WHERE digest=? OR (sid=? AND kind=? AND episode=?)",(sha,sid,kind,n)).fetchone():
            return None
        from dealers import check
        check(db,source,sid,kind,n,sha)
        if db.execute("SELECT 1 FROM intake_copy_reservations WHERE (story_id=? AND kind=? AND number=?) OR digest=?",(sid,kind,n,sha)).fetchone():
            return None
        return sid,target

    selected=route()
    if not selected:return False
    sid,target=selected
    if gateway.base()==gateway.CLOUD or path.resolve()!=path or not path.is_file():
        raise ValueError("Local Bot API and a regular export required")
    if media_probe(path,kind)[0]!=sha:raise ValueError("Export digest mismatch")
    verify_private(target,call)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if selected!=route():return False
        db.execute("INSERT INTO deliveries VALUES(?,?,?,?,?,?,NULL,'uncertain',?)",(sid,kind,n,sha,source,target,now))
    # Any crash after this commit requires archive evidence, never automatic reposting.
    result=call("sendDocument",chat_id=target,document=path.as_uri(),caption=f"Episode {n}",protect_content=True)
    if (str(result["chat"]["id"])!=target or result["caption"]!=f"Episode {n}"
            or type(result["message_id"])!=int or result["message_id"]<=0):
        raise ValueError("Unconfirmed archive")
    if not enqueue(db,result,delivery_sha=sha):raise ValueError("Archive not enabled for intake")
    return True


def tick(db):
    if os.getenv("BRIDGE_ENABLED")!="true" or os.getenv("AUTHORIZED_SOURCE_ENABLED")!="true":return
    from telegram_vault import api
    import logging
    root=Path(os.environ["BRIDGE_ROOT"])
    keys=json.loads(os.environ["BRIDGE_KEYS_JSON"])
    if not root.is_absolute() or root.resolve()!=root or not isinstance(keys,dict):
        raise ValueError("Invalid private export mount")
    count=0
    for source,key in keys.items():
        if not re.fullmatch("-100[0-9]+",source) or (root/source).is_symlink():
            raise ValueError("Invalid bridge provider")
        for path in sorted((root/source).glob("*.json")):
            try:
                if deliver(db,path,key,api,int(time.time())):count+=1
            except Exception as exc:
                logging.warning("Delivery held for %s (%s)",source,type(exc).__name__)
            if count>=3:return


def verify_received(db,row,sid,kind,n,sha):
    sent=db.execute("SELECT sid,kind,episode,digest FROM deliveries WHERE archive=? AND message=?",
                    (row["chat"],row["message"])).fetchone()
    if sent and tuple(sent)!=(sid,kind,n,sha):
        raise ValueError("Delivered archive does not match signed export")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("source")
    parser.add_argument("alias")
    parser.add_argument("first",type=int)
    parser.add_argument("files",nargs="+",type=Path)
    parser.add_argument("--confirm-unprotected-rights",required=True)
    args=parser.parse_args()
    export(args.root,args.source,args.alias,args.first,args.files,os.environ["BRIDGE_SIGNING_KEY"],args.confirm_unprotected_rights)
