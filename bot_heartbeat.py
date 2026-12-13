"""Process-local bot polling heartbeat; never stores Telegram tokens or updates."""
import os,time,json,tempfile
from pathlib import Path
def path(service="bot"):
    return Path(os.getenv(service.upper()+"_HEARTBEAT_PATH",f"/tmp/tsu-{service}-heartbeat.json"))
def reset(service="bot"):
    path(service).unlink(missing_ok=True)
def mark(now=None,service="bot"):
    p=path(service)
    fd,name=tempfile.mkstemp(prefix=".tsu-pulse-",dir=p.parent)
    try:
        with os.fdopen(fd,"w") as f:json.dump({"pid":os.getpid(),"at":time.time() if now is None else now},f)
        os.replace(name,p)
    finally:Path(name).unlink(missing_ok=True)
def healthy(now=None,max_age=180,service="bot"):
    now=time.time() if now is None else now
    try:
        d=json.loads(path(service).read_text())
        if type(d["pid"])!=int or d["pid"]<=0:return False
        os.kill(d["pid"],0)
        return 0<=now-float(d["at"])<=max_age
    except (OSError,ValueError,TypeError,KeyError):return False
if __name__=="__main__":
    print("Telegram polling heartbeat: "+("OK" if healthy() else "MISSING OR STALE"))
    raise SystemExit(0 if healthy() else 1)
