"""Verify and restore a private backup into a NEW directory only.
Never overwrite a live database, never publish or upload content.
"""
import argparse,hashlib,json,os,re,shutil,sqlite3,tempfile
from pathlib import Path
from contextlib import closing

def digest(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def inspect(snapshot):
    snap=Path(snapshot).resolve()
    source=snap/"store.db"
    m=json.loads((snap/"manifest.json").read_text())
    if not source.is_file() or digest(source)!=m["database_sha256"]:
        raise ValueError("Database checksum mismatch")
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok": raise ValueError("Database integrity failed")
        rows=db.execute("SELECT path,digest FROM episodes").fetchall()
    if len(rows)!=m["episodes"]: raise ValueError("Episode count mismatch")
    root=(snap.parent/"media").resolve()
    records=[]
    for rel,sha in rows:
        if not isinstance(sha,str) or not re.fullmatch("[a-f0-9]{64}",sha): raise ValueError("Invalid digest")
        if rel!=sha+".mp3": raise ValueError("Unexpected media path")
        blob=(root/(sha+".mp3")).resolve()
        if not blob.is_relative_to(root) or not blob.is_file() or digest(blob)!=sha: raise ValueError("Media missing or corrupted")
        records.append((blob,rel,sha))
    return source,records,m

def restore(snapshot,target):
    dest=Path(target).resolve()
    if dest.exists(): raise FileExistsError("Restore target must be new")
    if not dest.parent.is_dir(): raise ValueError("Restore parent must exist")
    source,records,m=inspect(snapshot)
    os.umask(0o077)
    stage=Path(tempfile.mkdtemp(prefix=".restore-",dir=dest.parent))
    try:
        shutil.copyfile(source,stage/"store.db")
        if digest(stage/"store.db")!=m["database_sha256"]: raise ValueError("Restored database checksum mismatch")
        media=stage/"media";media.mkdir()
        for blob,rel,sha in records:
            out=media/rel;shutil.copyfile(blob,out)
            if digest(out)!=sha: raise ValueError("Restored media checksum mismatch")
        if dest.exists(): raise FileExistsError("Destination created during restore")
        # Reserve the target exclusively; no overwrite of existing data.
        dest.mkdir(mode=0o700,exist_ok=False)
        for child in stage.iterdir(): child.rename(dest/child.name)
        stage.rmdir()
        return {"episodes":len(records),"destination":str(dest)}
    finally:
        if stage.exists(): shutil.rmtree(stage)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("snapshot");p.add_argument("--restore-to")
    a=p.parse_args()
    if a.restore_to: print(json.dumps(restore(a.snapshot,a.restore_to)))
    else:
        _,records,_=inspect(a.snapshot)
        print(json.dumps({"verified":True,"episodes":len(records)}))
