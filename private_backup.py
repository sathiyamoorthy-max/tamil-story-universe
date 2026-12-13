"""Copy a consistent database snapshot and immutable media to a private backup directory.
Run on the server with a separate backup volume mounted, not on public storage.
No destructive pruning, uploads, or secret export.
"""
import os,sqlite3,hashlib,tempfile,shutil,json,time
from pathlib import Path
from store import connect

def digest(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def backup(db_path,media_root,destination,include_remote=False,download=None):
    from media_cache import telegram_only
    if telegram_only() and include_remote:
        raise ValueError("Permanent media copies disabled by Telegram-only storage")
    source=Path(db_path).resolve();media=Path(media_root).resolve();dest=Path(destination).resolve()
    if dest==source.parent or dest.is_relative_to(source.parent) or dest.is_relative_to(media): raise ValueError("Use a separate backup directory")
    if not dest.is_dir() or not source.is_file(): raise ValueError("Backup destination or database unavailable")
    if os.stat(dest).st_dev==os.stat(source).st_dev: raise ValueError("Backup must use a separate filesystem")
    os.umask(0o077)
    snap=Path(tempfile.mkdtemp(prefix=".snapshot-",dir=dest))
    try:
        with connect(source) as db,sqlite3.connect(snap/"store.db") as target: db.backup(target)
        from remote_backup import remote_rows,backup_remote
        with sqlite3.connect(snap/"store.db") as target:
            if target.execute("PRAGMA integrity_check").fetchone()[0]!="ok": raise ValueError("Database integrity check failed")
            if target.execute("PRAGMA foreign_key_check").fetchone():raise ValueError("Broken database relationships")
            rows=target.execute("SELECT e.path,e.digest,t.file_id FROM episodes e LEFT JOIN telegram_audio t ON t.story_id=e.story_id AND t.number=e.number").fetchall()
            remote_items=remote_rows(target)
        blob=dest/"media";blob.mkdir(exist_ok=True)
        remote=0
        for rel,expected,file_id in rows:
            if len(expected)!=64 or any(c not in "0123456789abcdef" for c in expected): raise ValueError("Invalid digest")
            if rel=="telegram:"+expected:
                if not file_id: raise ValueError("Vault reference missing")
                remote+=1;continue
            if telegram_only():
                raise ValueError("Legacy audio requires a separate migration review")
            src=(media/rel).resolve()
            if not src.is_relative_to(media) or not src.is_file(): raise ValueError("Missing audio")
            out=blob/(expected+".mp3")
            if out.exists():
                if digest(out)!=expected: raise ValueError("Backup audio corrupted")
                continue
            fd,tmp=tempfile.mkstemp(dir=blob);os.close(fd);temp=Path(tmp)
            try:
                shutil.copyfile(src,temp)
                if digest(temp)!=expected: raise ValueError("Media checksum mismatch")
                os.replace(temp,out)
            finally: temp.unlink(missing_ok=True)
        manifest={"episodes":len(rows),"telegram_references":remote,"database_sha256":digest(snap/"store.db"),"created":int(time.time()),"remote_video_references":sum(r[2]=="video" for r in remote_items),"remote_media_complete":False}
        if include_remote:
            if download is None:
                from telegram_vault import fetch_audio
                download=fetch_audio
            manifest["remote_media_count"]=backup_remote(remote_items,dest/"remote-media",download)
            manifest["remote_media_complete"]=True
        (snap/"manifest.json").write_text(json.dumps(manifest))
        final=dest/("snapshot-"+time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())+"-"+snap.name[-8:])
        snap.rename(final)
        return final
    except Exception:
        shutil.rmtree(snap)
        raise

if __name__=="__main__":
    print(backup(os.environ["STORY_DB"],os.environ["MEDIA_ROOT"],os.environ["PRIVATE_BACKUP_DIR"],include_remote=os.getenv("PRIVATE_BACKUP_REMOTE_ENABLED","false").lower()=="true"))
