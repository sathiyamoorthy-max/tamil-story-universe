"""Import only from an operator-authorized, independently verified manifest."""
import argparse, hashlib, json, os, subprocess, shutil, tempfile, time
from pathlib import Path
from store import connect,init
from source_trust import verify_manifest
from import_qa import verify_transcript

def ingest(db,manifest,audio,root):
    verify_manifest(manifest,os.getenv("SOURCE_MANIFEST_KEY",""),os.getenv("REQUIRE_SIGNED_MANIFESTS","true").lower()=="true")
    if os.getenv("IMPORT_TRANSCRIPT_QA","false")=="true":
        verify_manifest(manifest,os.getenv("SOURCE_MANIFEST_KEY",""),True)
    if manifest.get("authorized") is not True: raise ValueError("Authorization missing")
    sid=manifest["story_id"]; number=manifest["episode"]
    if type(number)!=int or number<1: raise ValueError("Episode number invalid")
    if not db.execute("SELECT 1 FROM stories WHERE id=? AND licensed=1",(sid,)).fetchone(): raise ValueError("Story not licensed")
    root=Path(root); root.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=root,suffix=".mp3"); os.close(fd)
    try:
        shutil.copyfile(audio,tmp)
        h=hashlib.sha256()
        with open(tmp,"rb") as f:
            for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
        digest=h.hexdigest()
        if digest!=manifest["sha256"]: raise ValueError("Digest mismatch")
        # Decoded audio checksum detects identical PCM despite different file metadata.
        # It is not a fuzzy acoustic fingerprint or semantic story verification.
        result=subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-i",tmp,"-map","0:a:0","-ac","1","-ar","16000","-f","hash","-hash","sha256","-"],check=True,timeout=600,capture_output=True,text=True)
        fingerprint=result.stdout.strip().split("=",1)[-1]
        if len(fingerprint)!=64: raise ValueError("Audio checksum invalid")
        if os.getenv("IMPORT_TRANSCRIPT_QA","false")=="true": verify_transcript(tmp,manifest)
        with db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM episodes WHERE digest=? OR (story_id=? AND number=?)",(digest,sid,number)).fetchone(): raise ValueError("Duplicate episode")
            if db.execute("SELECT 1 FROM audio_fingerprints WHERE digest=?",(fingerprint,)).fetchone(): raise ValueError("Duplicate decoded audio")
            dest=root/(digest+".mp3")
            os.replace(tmp,dest)
            db.execute("INSERT INTO episodes VALUES(?,?,?,?)",(sid,number,digest,dest.name))
            db.execute("INSERT INTO audio_fingerprints VALUES(?,?,?)",(fingerprint,sid,number))
            db.execute("INSERT OR IGNORE INTO episode_events VALUES(?,?,?)",(sid,number,int(time.time())))
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("manifest"); p.add_argument("audio")
    a=p.parse_args()
    db=connect(os.environ.get("STORY_DB","data/store.db")); init(db)
    ingest(db,json.loads(Path(a.manifest).read_text()),a.audio,os.environ.get("MEDIA_ROOT","data/media"))
