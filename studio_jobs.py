"""Same-host job leases and bounded internal duplicate-script checks."""
import fcntl,hashlib,json,sqlite3
from pathlib import Path
from contextlib import contextmanager,closing
from studio_qa import normalize
@contextmanager
def lock(path):
    with Path(path).open("a+b") as f:
        try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:yield True
        finally:fcntl.flock(f,fcntl.LOCK_UN)
def file_digest(path):
    with Path(path).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def artifact_hashes(job):
    return {"script":file_digest(job/"script.txt"),"audio":file_digest(job/"audio.mp3")}
def matches(job,review):
    try:return review.get("artifacts")==artifact_hashes(job)
    except OSError:return False
def signature(text):
    canonical=normalize(text);words=canonical.split()
    if len(words)<20:raise ValueError("Script too short")
    shingles={hashlib.sha256(" ".join(words[i:i+5]).encode()).hexdigest()[:16] for i in range(len(words)-4)}
    return hashlib.sha256(canonical.encode()).hexdigest(),sorted(shingles)[:256]
def reserve(root,job_key,text):
    sha,sample=signature(text);current=set(sample)
    with closing(sqlite3.connect(Path(root)/"originality.db",timeout=15)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS script_index(job_key TEXT PRIMARY KEY,sha TEXT UNIQUE NOT NULL,sketch TEXT NOT NULL,updated INTEGER DEFAULT (unixepoch()))""")
        with db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM script_index WHERE sha=? AND job_key<>?",(sha,job_key)).fetchone():
                return {"passed":False,"reason":"Exact internal duplicate"}
            for key,encoded in db.execute("SELECT job_key,sketch FROM script_index WHERE job_key<>? ORDER BY updated DESC LIMIT 2000",(job_key,)):
                other=set(json.loads(encoded))
                if min(len(current),len(other))>=20 and len(current&other)/max(1,len(current|other))>=.70:
                    return {"passed":False,"reason":"Similar internal draft"}
            db.execute("INSERT INTO script_index(job_key,sha,sketch) VALUES(?,?,?) ON CONFLICT(job_key) DO UPDATE SET sha=excluded.sha,sketch=excluded.sketch,updated=unixepoch()",(job_key,sha,json.dumps(sample)))
            return {"passed":True,"reason":"No indexed internal duplicate detected","sha256":sha}
