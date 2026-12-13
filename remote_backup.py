"""Independent checksum-verified Telegram audio and video backup blobs."""
import hashlib,os,re,tempfile,shutil
import gateway
from pathlib import Path
def remote_rows(db):
    rows=[]
    for table,kind in (("telegram_audio","audio"),("video_assets","video")):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():continue
        sql=("SELECT t.story_id,t.number,e.digest,t.file_id FROM telegram_audio t JOIN episodes e ON e.story_id=t.story_id AND e.number=t.number" if kind=="audio" else "SELECT story_id,number,digest,file_id FROM video_assets")
        for sid,num,sha,fid in db.execute(sql):
            if not isinstance(sha,str) or not re.fullmatch(r"[a-f0-9]{64}",sha) or not fid:raise ValueError("Invalid remote media reference")
            rows.append((sid,num,kind,sha,fid))
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='episode_versions'").fetchone():
        for sid,num,kind,sha,fid in db.execute("SELECT story_id,number,kind,digest,file_id FROM episode_versions"):
            if not isinstance(sha,str) or not re.fullmatch(r"[a-f0-9]{64}",sha) or not fid:raise ValueError("Invalid historical media reference")
            rows.append((sid,num,kind,sha,fid))
    return rows
def blob_digest(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def checked_blob(root,sha):
    if not re.fullmatch(r"[a-f0-9]{64}",sha):raise ValueError("Invalid checksum")
    root=Path(root).resolve();p=root/(sha+".bin")
    if p.is_symlink() or not p.is_file() or blob_digest(p)!=sha:raise ValueError("Remote backup blob missing or corrupted")
    return p
def backup_remote(rows,root,download):
    from media_cache import telegram_only
    if telegram_only():
        raise ValueError("Permanent media copies disabled by Telegram-only storage")
    root=Path(root);root.mkdir(mode=0o700,exist_ok=True)
    if root.is_symlink():raise ValueError("Remote backup directory must not be a symlink")
    for _,_,_,sha,fid in rows:
        out=root/(sha+".bin")
        if out.exists() or out.is_symlink():checked_blob(root,sha);continue
        data=download(fid)
        if not isinstance(data,(bytes,Path)) or not data or gateway.digest(data)!=sha:raise ValueError("Remote media checksum mismatch")
        fd,name=tempfile.mkstemp(prefix=".blob-",dir=root)
        try:
            with os.fdopen(fd,"wb") as f:
                if isinstance(data,Path):
                    with data.open("rb") as src:shutil.copyfileobj(src,f,1024*1024)
                else:f.write(data)
                f.flush();os.fsync(f.fileno())
            if blob_digest(Path(name))!=sha:raise ValueError("Remote copy changed")
            os.replace(name,out)
        finally:Path(name).unlink(missing_ok=True)
    return len(rows)
def verify_remote(rows,root,manifest):
    if manifest.get("remote_media_count")!=len(rows):raise ValueError("Remote media count mismatch")
    return [(checked_blob(root,sha),sha+".bin",sha) for _,_,_,sha,_ in rows]
