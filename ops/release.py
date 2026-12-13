"""Read-only default. Operator rehearsal returns to the old service. No imports from the app checkout."""
import argparse
import contextlib
import fcntl
import hashlib
import io
import tarfile
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from urllib.parse import urlsplit

PREVIOUS = "8a911a6e92a001fa4c38d9ded32b5727a5685b61"
BASE = "357db3b2550a9834987d034855a5f6c84e690359"
BASE_CONTROL = "3c8936d5bc1d7c45c6e929567dd2e0ac286d8b5c82ec0bce226b59ffda6d803b"
BASE_WINDOW = "40c740407e304f3aa84e7f34b24b7f46e9ff9cc45fbc83f459aedb580e04d2ac"
TARGET = "a524946ad2b55a680a96bb6d2abeba2cabfef8a7"
PROFILES = ("web","bot-only")
OBSERVATIONS = {
    "web": {"signed-login","owner-panel","library","owner-reply"},
    "bot-only": {"owner-reply","native-channels","native-integrations","native-dealers","native-stories","native-plan","native-library","native-finish"},
}
REPO = "sathiyamoorthy-max/tamil-story-universe"
BRANCH = "owner-auto-route-intake"
ACTORS = ("bot", "worker", "catalogue")
OFF = ("LIVE_PAYMENTS_ENABLED", "STARS_REFUNDS_ENABLED", "MANUAL_UPI_ENABLED", "MANUAL_UPI_TESTED",
       "WEB_CHECKOUT_ENABLED", "WEB_PROVIDER_TESTED", "WEB_RECONCILE_ENABLED", "RECURRING_STARS_ENABLED")
WINDOW_OFF = ("STUDIO_ENABLED", "AUTO_MARKETING_ENABLED", "META_MARKETING_ENABLED",
              "CAMPAIGNS_ENABLED", "BRIDGE_ENABLED", "AUTHORIZED_SOURCE_ENABLED",
              "DEALER_SYNC_ENABLED", "UPSTREAM_WATCH_ENABLED", "STUDIO_PUBLISH_ENABLED")
WINDOW_PATH = Path(__file__).with_name("window.py")
WINDOW = WINDOW_PATH.read_text()
PROTOCOL = runpy.run_path(str(WINDOW_PATH))
MIB = 1024**2
HOST = {k:os.environ[k] for k in ("PATH","HOME","LANG","USER","SSH_AUTH_SOCK","TERM") if k in os.environ}
HOST["XDG_RUNTIME_DIR"] = "/run/user/"+str(os.getuid())
HOST["GIT_TERMINAL_PROMPT"] = "0"
HOST["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes"
DOCKER = ["docker","--host=unix:///var/run/docker.sock"]
# Git blob IDs cover every root application source, including the frontend.
MANIFEST = """
import hashlib,json,os,pathlib
p=pathlib.Path('/app')
files={f.name:f for f in p.iterdir() if f.suffix in ('.py','.html','.js') or f.name in ('catalogue.json','requirements.txt')}
assert all(f.is_file() and not f.is_symlink() for f in files.values())
def blob(f):
    b=f.read_bytes()
    return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\\0'+b).hexdigest()
print(json.dumps({n:blob(f) for n,f in files.items()}))
"""
# Return numeric bot IDs only. Never return the secret suffix of another service's token.
BOT_IDS = r'{{range .Config.Env}}{{$p := split . "="}}{{if or (eq (index $p 0) "TELEGRAM_BOT_TOKEN") (eq (index $p 0) "BOT_TOKEN")}}{{if gt (len $p) 1}}{{$v := split (index $p 1) ":"}}{{if gt (len $v) 1}}{{index $v 0}} {{end}}{{end}}{{end}}{{end}}'


class Hold(RuntimeError):
    pass


def progress(*args):
    # A broken SSH output stream must never interrupt fencing or recovery.
    with contextlib.suppress(OSError):
        print(*args,flush=True)


def require(condition, detail):
    if not condition:
        raise Hold(detail)


def run(*args, body=None, out=None, timeout=90, pass_fds=(), raw=False, stdin=None):
    try:
        result = subprocess.run(args, env=HOST, stdout=out or subprocess.PIPE, input=body, stdin=stdin,
                                stderr=subprocess.PIPE, timeout=timeout, pass_fds=pass_fds, check=True)
    except (OSError,subprocess.SubprocessError) as exc:
        if args[-1] in ("identity","identity-quiet") and isinstance(exc,subprocess.CalledProcessError):
            parsed=protocol((exc.stdout or b"").decode("utf8","replace"))
            if parsed.get("exception"):
                raise Hold("Identity check "+json.dumps(parsed,sort_keys=True)) from None
        raise Hold("Command failed or timed out at "+str(args[0])+" "+str(args[2] if args[0]=="docker" else "check")) from None
    if not out:
        return result.stdout if raw else result.stdout.decode().strip()


def docker(*args, **kwargs):
    return run(*DOCKER,*args,**kwargs)


def inspect(cid):
    return json.loads(docker("container","inspect",cid))[0]


def env_of(item):
    return dict(v.split("=",1) for v in item["Config"]["Env"] if "=" in v)


def owner(env):
    return env.get("OWNER_TELEGRAM_ID") or env.get("ADMIN_TELEGRAM_ID","")


def legacy_guard():
    base=Path.home()/".config/systemd/user"
    name="tamil-story-update.timer"
    require(not (base/"timers.target.wants"/name).is_symlink(),"Legacy TSU updater is enabled")
    bus=Path(HOST["XDG_RUNTIME_DIR"])/"bus"
    if bus.exists():
        units=run("systemctl","--user","list-units","--state=active,activating,reloading",
                  "--no-legend","--no-pager",name,"tamil-story-update.service")
        require(not units,"Legacy TSU updater is running")
    else:
        require(not (base/name).exists(),"Cannot verify user timer. Check the TSU updater manually.")


def payment_guard(env):
    require(all(env.get(key,"false").strip().lower() in ("","0","false","no","off") for key in OFF),
            "Existing payment switches are not off. No intervention attempted.")


def check_env(env,profile="web"):
    require(profile in PROFILES,"Explicit supported release profile required")
    payment_guard(env)
    require(re.fullmatch(r"[1-9]\d{4,15}:[A-Za-z0-9_-]{24,100}",env.get("TELEGRAM_BOT_TOKEN",""))
            and re.fullmatch(r"[1-9]\d{0,15}",owner(env)) and len(env.get("APP_SECRET",""))>=32,
            "Existing bot, owner or secret is missing")
    require(env.get("STORY_DB")=="/data/store.db" and env.get("MEDIA_ROOT")=="/data/media",
            "Nonstandard database layout. Review before release.")
    if profile=="web":
        u = urlsplit(env.get("MINIAPP_URL",""))
        require(u.scheme=="https" and u.hostname and not u.username and not u.password and u.path in ("","/")
                and not u.fragment and not u.query, "Check existing Mini App HTTPS origin")
    else:
        require(0<int(owner(env))<2**52,"Invalid private owner Telegram ID")
        if env.get("TELEGRAM_VAULT_ENABLED")=="true":
            require(re.fullmatch(r"-100[0-9]+",env.get("TELEGRAM_VAULT_CHAT_ID","")),
                    "Invalid enabled Telegram vault")
    require(not env.get("LOCAL_BOT_API_URL"), "Do not switch Bot API transport during the handoff")


def sha(value):
    require(isinstance(value,str) and re.fullmatch("[0-9a-f]{40}",value),"Full Git SHA required")
    return value


def check_manifest(expected, actual):
    require(len(expected)>50 and expected==actual, "Runtime source differs from reviewed Git tree")


def verify_backup(path):
    with contextlib.closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
        require(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
                and not db.execute("PRAGMA foreign_key_check").fetchone(),"Snapshot integrity failed")
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required={"stories","orders","grants","payment_review","telegram_inbox","telegram_audio","episodes"}
        require(required<=tables,"Missing business data tables")
        require(not db.execute("SELECT 1 FROM telegram_inbox WHERE state='copying' LIMIT 1").fetchone(),
                "Reconcile pending Telegram copies first")
        if "channel_jobs" in tables:
            require(not db.execute("SELECT 1 FROM channel_jobs WHERE state IN ('uncertain','copying') LIMIT 1").fetchone(),
                    "Reconcile pending channel imports before cutover")
        if "native_requests" in tables:
            require(not db.execute("SELECT 1 FROM native_requests WHERE state IN ('uncertain','pending') LIMIT 1").fetchone(),
                    "Reconcile outstanding native deliveries before cutover")
        for table in ("intake_copy_reservations","deliveries","campaigns"):
            if table in tables:
                predicate="" if table=="intake_copy_reservations" else " WHERE state='uncertain'"
                require(not db.execute("SELECT 1 FROM "+table+predicate+" LIMIT 1").fetchone(),
                        "Resolve uncertain external effects before cutover")
    with path.open("rb") as src:
        return hashlib.file_digest(src,"sha256").hexdigest()


def write(path,obj):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(json.dumps(obj,sort_keys=True).encode())
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name,path)
    fd=os.open(path.parent,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)


def read(path):
    require(path.is_file() and not path.is_symlink(),"No verified state at "+path.name)
    return json.loads(path.read_text())


def private(folder):
    folder.mkdir(mode=0o700,exist_ok=True,parents=True)
    require(not folder.is_symlink() and folder.stat().st_uid==os.getuid() and folder.stat().st_mode & 0o077==0,
            "Private state directory required")


def locked(path):
    file=os.fdopen(os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600),"r+")
    try:
        fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        file.close()
        raise Hold("Another update is running") from None
    return file


def wait_for(check, name, seconds=110):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        if check():return
        time.sleep(2)
    raise Hold("Deadline expired for "+name)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def web_ready():
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect()).open(
                "http://127.0.0.1:8091/health",timeout=4) as r:
            return r.status==200 and json.loads(r.read(1024)).get("status")=="ok"
    except (OSError, ValueError):
        return False


def healthy(cid,kind,new):
    state=inspect(cid)["State"]
    if not state["Running"] or state["Restarting"] or state["OOMKilled"]:return False
    if kind=="catalogue":
        return web_ready()
    if kind=="worker" and not new:
        return True  # 8a911a6 has no worker heartbeat.
    check="import bot_heartbeat as b; assert b.healthy("+("max_age=150,service='worker'" if kind=="worker" else "max_age=90")+")"
    try:
        docker("exec",cid,"python","-c",check,timeout=8)
        return True
    except Hold:
        return False


def pulse(cid):
    return float(docker("exec",cid,"python","-c",
        "import bot_heartbeat as b,json; assert b.healthy(max_age=90); print(json.loads(b.path().read_text())['at'])"))


def quiet_pollers(number, allowed):
    # Include restarting instances. Never change an unrecognized container.
    for cid in docker("ps","--no-trunc","-q").split():
        if cid not in allowed:
            ids=docker("inspect","--format",BOT_IDS,cid).split()
            require(number not in ids, "Another container holds the same bot identity")


@contextlib.contextmanager
def env_file(values):
    # The effective runtime values are passed over an anonymous descriptor, never argv, logs or disk.
    fd=os.memfd_create("tsu-runtime",os.MFD_CLOEXEC)
    try:
        for k,v in values.items():
            require(re.fullmatch("[A-Za-z_][A-Za-z0-9_]*",k) and not any(c in v for c in "\r\n\0"),
                    "Unsupported configuration format")
            line=f"{k}={v}\n".encode()
            require(os.write(fd,line)==len(line),"Short config write")
        os.lseek(fd,0,os.SEEK_SET)
        yield "/proc/self/fd/"+str(fd),(fd,)
    finally:
        os.close(fd)


def check_evidence(receipt, approval, release, now):
    require(receipt["release"]==approval["release"]==release and receipt["session"]==approval["session"],
            "Approval does not match the tested release, image, configuration or live services")
    profile=release.get("profile","web")
    require(profile in PROFILES and set(receipt["events"]) >= OBSERVATIONS[profile] | {"restored"}
            and 0 <= now-receipt["completed"] <= 86400, "Incomplete or stale same-bot evidence")
    require(receipt["completed"] <= approval["time"] <= now < approval["time"]+3600,
            "Maintenance approval expired")
    require(approval["offsite"] and approval["drained"],"Backup and drain approval required")


def protocol(log):
    """Parse only a finite vocabulary and bounded numbers. Never persist arbitrary log text."""
    result={}
    for line in log.splitlines():
        parts=line.split()
        if len(parts)==3 and parts[:2]==["TSU","stage"] and parts[2] in PROTOCOL["STAGES"]:
            if "exception" not in result:
                result["stage"]=parts[2]
        elif len(parts)==8 and parts[:2]==["TSU","failure"]:
            stage,kind,source,number,status,errno=parts[2:]
            if (stage in PROTOCOL["STAGES"] and kind in PROTOCOL["EXCEPTIONS"]
                    and source in PROTOCOL["SOURCES"] and re.fullmatch("[0-9]{1,6}",number)
                    and re.fullmatch("0|[1-5][0-9]{2}",status) and re.fullmatch("[0-9]{1,4}",errno)):
                result.update(stage=stage,exception=kind,source=source,line=int(number),
                              http=int(status) or None,errno=int(errno) or None)
        elif line=="TSU conflict":
            result["conflict"]=True
        elif line=="TSU refused":
            result["refused"]=True
        elif line=="TSU diagnostic-ready":
            result["diagnostic_ready"]=True
    if result.get("http")==409:
        result["conflict"]=True
    return result


def failure_fields(exc):
    name,source,number,_,_=PROTOCOL["error_fields"](exc)
    return dict(exception=name,source=source,line=number)


def transcript(cid):
    return docker("logs","--tail","300",cid,raw=True,timeout=10).decode("utf8","replace")


def snapshot_private(path):
    require(os.path.lexists(path),"Missing private snapshot or receipt")
    st=path.lstat()
    require(path.is_file() and not path.is_symlink() and st.st_uid==os.getuid()
            and st.st_nlink==1 and st.st_mode & 0o077==0,"Unsafe private snapshot or receipt")


# The production process keeps polling. Only reads of the bot's own channel permissions
# run in this separate process. No token or channel ID on argv, disk or stdout.
CHANNEL_CHECK = r"""
import json,os,re,sys,urllib.request
class Deny(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),Deny())
token=os.environ["TELEGRAM_BOT_TOKEN"]
def call(method,**kw):
    if method not in ("getChat","getChatMember"):raise ValueError()
    url="https://api.telegram.org/bot"+token+"/"+method
    req=urllib.request.Request(url,data=json.dumps(kw).encode(),headers={"Content-Type":"application/json"})
    with opener.open(req,timeout=8) as response:
        reply=json.loads(response.read(1048576))
    if reply.get("ok") is not True:raise ValueError()
    return reply["result"]
try:
    chats=json.load(sys.stdin)
    if not 1<=len(chats)<=25:raise ValueError()
    uid=int(token.partition(":")[0])
    for item in chats:
        if not re.fullmatch("-100[0-9]+",item):raise ValueError()
        chat=call("getChat",chat_id=item)
        if (str(chat["id"])!=item or chat["type"]!="channel" or chat.get("username")
                or chat.get("active_usernames") or chat.get("linked_chat_id")):raise ValueError()
        m=call("getChatMember",chat_id=item,user_id=uid)
        if m["user"]["id"]!=uid or m["status"]!="administrator" or m.get("can_post_messages") is not True:
            raise ValueError()
except Exception:
    sys.exit(1)
print("verified")
"""


def operating_settings(env, vault):
    """No path, token, executable or arbitrary environment override from private state."""
    if vault:
        require(type(vault) is str and re.fullmatch("-100[0-9]{1,16}",vault),"Invalid private channel ID")
    out={"TELEGRAM_ONLY_STORAGE":"true","STUDIO_ENABLED":"false","STUDIO_PUBLISH_ENABLED":"false",
         "BRIDGE_ENABLED":"false","PUBLISHER_SYNC_ENABLED":"false","AUTHORIZED_SOURCE_ENABLED":"false",
         "MEDIA_CACHE_DIR":env.get("MEDIA_CACHE_DIR") or "/data/tsu-playback",
         "TELEGRAM_VAULT_ENABLED":"true" if vault else "false"}
    if vault:
        out["TELEGRAM_VAULT_CHAT_ID"]=vault
    path=Path(out["MEDIA_CACHE_DIR"])
    require(path.is_relative_to("/data") and len(path.parts)>=3 and ".." not in path.parts
            and path.parts[2] not in ("media","backups","inbox","store.db","studio"),
            "Review dedicated cache directory under /data")
    for key,limit in (("MEDIA_CACHE_MAX_MB",256),("MEDIA_CACHE_MAX_FILES",16),
                      ("MEDIA_CACHE_TTL_SECONDS",1800),("MEDIA_MIN_FREE_MB",2048),("DATA_MIN_FREE_MB",2048)):
        value=int(env.get(key) or limit)
        lower=key in ("MEDIA_MIN_FREE_MB","DATA_MIN_FREE_MB")
        require(value>=0 if lower else value>0,"Invalid cache policy")
        out[key]=str(max(limit,value) if lower else min(limit,value))
    return out


def verified_trace(state, session, spec, completed):
    path=state/(session+"-window-evidence.json")
    snapshot_private(path)
    trace=read(path)
    require(trace.get("kind")=="window" and trace.get("application")==spec["target"]
            and trace.get("controller")==spec["controller"] and trace.get("stage")=="complete"
            and type(trace.get("exit_code")) is int and trace["exit_code"]==0 and trace.get("oom_killed") is False
            and type(trace.get("at")) is int and 0<trace["at"]<=completed
            and not any(trace.get(k) for k in ("exception","controller_error","refused","conflict",
                                              "inspect_unavailable","logs_unavailable","write_failed")),
            "Missing or inconsistent completion evidence")


ONLINE_BACKUP = """
from contextlib import closing
import hashlib, os, pathlib, sqlite3, sys, shutil, time
db=pathlib.Path("/data/store.db")
limit=320*1024**2
assert os.statvfs(db.parent).f_flag & os.ST_RDONLY
assert db.is_file() and not db.is_symlink() and 0<db.stat().st_size<limit
for suffix in ("-wal","-shm","-journal"):
    assert not pathlib.Path(str(db)+suffix).is_symlink()
deadline=time.monotonic()+130
def progress(status,remaining,total):
    if time.monotonic()>deadline or total*page>=limit:
        raise TimeoutError()
tmp=pathlib.Path("/tmp/online.db")
def stamp():
    st=db.lstat()
    return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
def idle():
    return not any(os.path.lexists(str(db)+suffix) for suffix in ("-wal","-shm","-journal"))
before=stamp()
with db.open("rb") as stream:
    wal_format=stream.read(20)[18:20]==bytes([2,2])
if wal_format and idle():
    # A cleanly closed WAL database has no sidecars. SQLite would try to create
    # them on the read-only mount. Require two identical reads, stable inode and
    # no journal throughout. Only open this private tmpfs copy with SQLite.
    with db.open("rb") as src,tmp.open("xb") as dst:
        shutil.copyfileobj(src,dst,1024*1024)
    assert idle() and before==stamp()
    with db.open("rb") as src,tmp.open("rb") as dst:
        assert hashlib.file_digest(src,"sha256").digest()==hashlib.file_digest(dst,"sha256").digest()
    assert idle() and before==stamp()
else:
    # Live WAL needs SQLite locking and the real SHM. Never ignore either.
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=5)) as source:
        source.execute("PRAGMA query_only=ON")
        page=source.execute("PRAGMA page_size").fetchone()[0]
        with closing(sqlite3.connect(tmp)) as dst:
            source.backup(dst,pages=256,progress=progress,sleep=0.05)
with closing(sqlite3.connect(tmp)) as dst:
    assert dst.execute("PRAGMA journal_mode=DELETE").fetchone()[0]=="delete"
    assert dst.execute("PRAGMA quick_check").fetchall()==[("ok",)]
assert 0<tmp.stat().st_size<limit
with tmp.open("rb") as stream:
    shutil.copyfileobj(stream,sys.stdout.buffer,1024*1024)
"""


class Release:
    def __init__(self,root,state,target=TARGET,profile="web"):
        require(profile in PROFILES,"Unknown release profile")
        self.profile=profile
        self.root=root.resolve()
        self.state=state
        self.target=sha(target)
        self.journal=state/"transition.json"
        self.active=state/"active.json"
        self.trial=state/"observed.json"
        self.approval=state/"approved.json"

    def git(self,*args):
        return run("git","-C",str(self.root),*args)

    def manifest(self,revision):
        raw=self.git("ls-tree",sha(revision))
        entries={}
        for line in raw.splitlines():
            info,name=line.split("\t",1)
            if name.endswith((".py",".js",".html")) or name in ("catalogue.json","requirements.txt"):
                entries[name]=info.split()[-1]
        return entries

    def discover(self):
        if os.path.lexists(self.active):
            snapshot_private(self.active)
            active=read(self.active)
            require(active["root"]==str(self.root),"Different production root")
            return active["ids"],sha(active["sha"])
        ids={}
        for cid in docker("ps","--no-trunc","-q","--filter",
                          "label=com.docker.compose.project.working_dir="+str(self.root)).split():
            item=inspect(cid)
            kind=item["Config"]["Labels"].get("com.docker.compose.service","")
            require(kind in ACTORS and kind not in ids,"Unexpected replica or extra TSU writer")
            ids[kind]=cid
        require(set(ids)==set(ACTORS),"Expected running catalogue, worker and bot in this Compose directory")
        return ids,BASE

    def active_record(self,version,ids):
        snapshot_private(self.active)
        active=read(self.active)
        session=active.get("session","")
        require(active.get("root")==str(self.root) and active.get("sha")==version
                and version in (BASE,TARGET) and active.get("ids")==ids and set(ids)==set(ACTORS)
                and all(re.fullmatch("[a-f0-9]{64}",cid) for cid in ids.values())
                and re.fullmatch("[a-f0-9]{16}",session),"Unknown active deployment")
        record=self.state/(session+"-active.json")
        snapshot_private(record)
        j=read(record)
        prior=j["release"]
        fingerprint=BASE_CONTROL if version==BASE else hashlib.sha256(Path(__file__).read_bytes()+WINDOW.encode()).hexdigest()
        require(j.get("mode")=="production" and j.get("phase")=="active" and j.get("session")==session
                and j.get("pending")==ids and prior.get("root")==str(self.root)
                and prior.get("target")==version and prior.get("profile")==self.profile=="bot-only"
                and prior.get("controller")==fingerprint,"Unverified active release journal")
        return j

    @staticmethod
    def check_managed(item,kind,j,declared):
        cfg=item["Config"]
        labels=cfg["Labels"]
        spec=j["release"]
        require(item["Id"]==j["pending"][kind] and item["Image"]==spec["image"]
                and labels.get("tsu.session")==j["session"] and labels.get("tsu.role")==kind
                and cfg.get("Entrypoint")==["python"] and cfg["User"]=="10001"
                and item["HostConfig"]["ReadonlyRootfs"],"Unexpected managed service")
        cmd=cfg["Cmd"]
        if kind=="bot":
            digest=BASE_WINDOW if spec["target"]==BASE else hashlib.sha256(WINDOW.encode()).hexdigest()
            require(len(cmd)==3 and cmd[0]=="-c" and cmd[2]=="poll"
                    and hashlib.sha256(cmd[1].encode()).hexdigest()==digest,"Unexpected active poller")
        else:
            expected=["worker.py"] if kind=="worker" else ["-m","gunicorn","--bind","0.0.0.0:8091",
                      "--workers","2","--threads","4","--timeout","120","app:app"]
            require(cmd==expected,"Unexpected managed runtime")
        operating=spec["operating"]
        vault=operating.get("TELEGRAM_VAULT_CHAT_ID")
        require(vault and operating==operating_settings(declared,vault)
                and (declared.get("TELEGRAM_VAULT_ENABLED")!="true" or declared.get("TELEGRAM_VAULT_CHAT_ID")==vault),
                "Review active storage policy before update")
        declared.update(operating)
        declared.update({k:"false" for k in OFF})
        declared.update(TSU_RELEASE_MODE="bot-only",TSU_TESTED_SHA=spec["target"],MINIAPP_URL="",
                        WEBSITE_HOST="",PYTHONDONTWRITEBYTECODE="1",PYTHONUNBUFFERED="1")

    def verify_image(self,tag,revision):
        img=json.loads(docker("image","inspect",tag))[0]
        require(img["Os"]=="linux" and img["Architecture"]=="arm64" and img["Config"]["WorkingDir"]=="/app"
                and not img["Config"].get("Volumes") and not img["Config"].get("OnBuild"),
                "Unverified candidate layout")
        require(re.fullmatch("sha256:[a-f0-9]{64}",img["Id"]),"Invalid image id")
        check_manifest(self.manifest(revision),json.loads(docker("run","--rm","--pull=never","--read-only",
                     "--network=none","--cap-drop=ALL","--user=10001","--entrypoint=python",
                     img["Id"],"-I","-S","-c",MANIFEST)))
        return img

    def overlay(self):
        # Keep .env, working files and the Git directory out of the Docker context.
        self.git("merge-base","--is-ancestor",BASE,self.target)
        before,after=self.manifest(BASE),self.manifest(self.target)
        changed=sorted(k for k in after if after[k]!=before.get(k))
        require(changed and before.keys()<=after.keys() and
                all(re.fullmatch(r"[A-Za-z0-9_]+\.py",k) for k in changed),
                "A Python-only image update is not possible")
        for name in ("Dockerfile","Dockerfile.staging","requirements.txt"):
            require(self.git("rev-parse",BASE+":"+name)==self.git("rev-parse",self.target+":"+name),
                    "Runtime dependencies changed. A new reviewed build is required.")
        recipe=("FROM tsu-candidate:"+BASE[:7]+"\nCOPY --chmod=0644 "+
                json.dumps(changed+["/app/"])+"\nLABEL org.opencontainers.image.revision="+self.target+"\n")
        data=io.BytesIO()
        with tarfile.open(fileobj=data,mode="w") as tar:
            for name in ["Dockerfile",*changed]:
                content=(recipe.encode() if name=="Dockerfile" else
                         run("git","-C",str(self.root),"cat-file","blob",after[name],raw=True))
                info=tarfile.TarInfo(name)
                info.size=len(content)
                info.mode=0o644
                tar.addfile(info,io.BytesIO(content))
        return data.getvalue()

    def candidate(self,prepare):
        tag="tsu-candidate:"+self.target[:7]
        if not docker("image","ls","-q","--no-trunc",tag):
            require(prepare,"Candidate not prepared. Run the approved prepare step before maintenance.")
            original="tsu-candidate:"+BASE[:7]
            if not docker("image","ls","-q","--no-trunc",original):
                verified=self.verify_image(self.old["bot"]["Image"],BASE)
                require(not docker("image","ls","-q",original),"Base tag appeared during preparation")
                docker("tag",verified["Id"],original)
            base=self.verify_image(original,BASE)
            content=self.overlay()
            print("Creating a local Python-only layer on the verified 357db3b image.",flush=True)
            result=docker("build","--quiet","--pull=false","--network=none","-",body=content,timeout=300)
            ident=result.splitlines()[-1]
            require(re.fullmatch(r"sha256:[0-9a-f]{64}",ident),"Docker did not return an image ID")
            new=self.verify_image(ident,self.target)
            layers=base["RootFS"]["Layers"]
            require(layers and new["RootFS"]["Layers"][:-1]==layers,"Unexpected base image layers")
            require(not docker("image","ls","-q",tag),"Candidate appeared during build")
            docker("tag",ident,tag)
        return self.verify_image(tag,self.target)["Id"]

    def validate_vault(self,channel):
        require(re.fullmatch(r"-100[0-9]{1,16}",channel),"Invalid private vault ID")
        try:
            reply=docker("exec","-i",self.ids["bot"],"python","-I","-B","-c",CHANNEL_CHECK,
                         body=json.dumps([channel]).encode(),timeout=25)
        except Hold:
            raise Hold("Cannot verify private channel, existing bot admin and posting permission") from None
        require(reply=="verified","Unverified private destination")

    def storage_policy(self,setup=False):
        env=self.env["bot"]
        keys=("TELEGRAM_VAULT_ENABLED","TELEGRAM_VAULT_CHAT_ID","TELEGRAM_STORY_CHANNELS_JSON",
              "TELEGRAM_VAULT_SOURCES_JSON","TELEGRAM_ONLY_STORAGE","MEDIA_CACHE_DIR",
              "MEDIA_CACHE_MAX_MB","MEDIA_CACHE_TTL_SECONDS","MEDIA_MIN_FREE_MB","MEDIA_CACHE_MAX_FILES","DATA_MIN_FREE_MB")
        require(all(e.get(k)==env.get(k) for k in keys for e in self.env.values()),
                "Storage policy differs across services")
        path=self.state/"vault.json"
        channel=env.get("TELEGRAM_VAULT_CHAT_ID","") if env.get("TELEGRAM_VAULT_ENABLED")=="true" else ""
        save=False
        if os.path.lexists(path):
            snapshot_private(path)
            record=read(path)
            require(record.get("root")==str(self.root) and record.get("number")==self.number
                    and record.get("chat") and (not channel or channel==record["chat"]),
                    "Private vault configuration conflicts with current deployment")
            channel=record["chat"]
        elif not channel and setup:
            require(sys.stdin.isatty(),"Interactive setup only")
            channel=input("Optional authorized private vault -100… (Enter = trial without media) > ").strip()
            save=bool(channel)
        policy=operating_settings(env,channel)
        if channel:
            require(channel not in json.loads(env.get("TELEGRAM_STORY_CHANNELS_JSON") or "{}").values(),
                    "Common channel already used as a dedicated vault")
            self.validate_vault(channel)
            if save:
                write(path,dict(root=str(self.root),number=self.number,chat=channel))
            progress("Private vault and bot posting permission verified. No message sent.")
        else:
            progress("Vault OFF. Menus only. Production approval blocked.")
        return policy

    def validate(self, promotion=False, prepare=False, before_drain=False, setup=False):
        require(not self.journal.exists(),"Incomplete release. Use recover first.")
        require(os.getuid()!=0 and os.uname().machine=="aarch64","Run as the Oracle ARM64 Docker owner")
        legacy_guard()
        remote=self.git("remote","get-url","origin")
        require(remote.removesuffix(".git") in ("https://github.com/"+REPO,"git@github.com:"+REPO),
                "Unexpected repository")
        config=self.root/".env"
        require(config.is_file() and not config.is_symlink() and config.stat().st_mode & 0o077==0,
                "Protect existing .env as a private file before maintenance")
        self.ids,self.previous=self.discover()
        require(self.target==TARGET,"Use a separately reviewed controller for a different application SHA")
        require(self.previous!=self.target,"This release is already selected")
        require(self.previous==BASE,"Unexpected installed revision. Review the running release first.")
        ref="refs/heads/"+("main" if promotion else BRANCH)
        head=self.git("ls-remote","--exit-code","origin",ref).split()[0]
        require(head==self.target,"Requested revision is not the exact approved remote head")
        self.git("merge-base","--is-ancestor",self.previous,self.target)
        before=self.manifest(self.previous)
        require(self.git("hash-object","compose.yaml") in {self.git("rev-parse",r+":compose.yaml")
                for r in (PREVIOUS,BASE,self.target)}, "Review unexpected Compose configuration")
        configured=json.loads(docker("compose","-f",str(self.root/"compose.yaml"),"--env-file",str(config),
                                     "--profile","telegram","config","--format","json"))["services"]
        self.old={k:inspect(cid) for k,cid in self.ids.items()}
        self.env={k:env_of(r) for k,r in self.old.items()}
        managed=self.active_record(self.previous,self.ids) if self.active.exists() else None
        self.token=self.env["bot"]["TELEGRAM_BOT_TOKEN"]
        self.number=self.token.split(":")[0]
        project=None
        volumes=set()
        for kind,item in self.old.items():
            e=self.env[kind]
            check_env(e,self.profile)
            declared=configured[kind]["environment"]
            payment_guard(declared)
            require(owner(declared)==owner(e) and all(declared.get(k)==e.get(k)
                    for k in ("TELEGRAM_BOT_TOKEN","APP_SECRET")+(("MINIAPP_URL",) if not managed else ())),
                    "Check existing identity and Mini App settings in .env")
            expected_env=dict(declared)
            if managed:
                self.check_managed(item,kind,managed,expected_env)
            require(all(v is not None and e.get(key)==v for key,v in expected_env.items()),
                    "Existing .env differs from the running service. Review configuration first.")
            require(all(e.get(key)==self.env["bot"].get(key) for key in
                        ("TELEGRAM_BOT_TOKEN","APP_SECRET","MINIAPP_URL")) and owner(e)==owner(self.env["bot"]),
                    "Configuration differs between services")
            expected={"bot":"bot.py","worker":"worker.py","catalogue":"app:app"}[kind]
            require(managed or (not item["Config"].get("Entrypoint") and item["Config"]["Cmd"][-1]==expected),
                    "Unexpected command in production service")
            require(item["HostConfig"]["RestartPolicy"]["Name"] in ("unless-stopped","no",""),
                    "Unsafe automatic restart policy")
            require(healthy(self.ids[kind],kind,self.previous!=PREVIOUS),"Previous service unhealthy")
            networks=list(item["NetworkSettings"]["Networks"])
            require(len(networks)==1 and networks[0] not in ("host","none"),"Unexpected network topology")
            if not managed:
                label=item["Config"]["Labels"]["com.docker.compose.project"]
                require(not project or project==label,"Mixed production projects")
                project=label
            mounts=[m for m in item["Mounts"] if not (managed and m["Type"]=="tmpfs" and m["Destination"]=="/tmp")]
            require(len(mounts)==1 and mounts[0]["Destination"]=="/data" and mounts[0]["RW"] and
                    mounts[0]["Type"] in ("volume","bind"),"Unreviewed storage layout")
            volumes.add(mounts[0]["Source"])
            if kind=="bot":data_mount=mounts[0]
            check_manifest(before,json.loads(docker("exec",item["Id"],"python","-I","-S","-c",MANIFEST)))
        require(len({tuple(r["NetworkSettings"]["Networks"]) for r in self.old.values()})==1,
                "Mixed production networks")
        require(len(volumes)==1,"Services do not share one database volume")
        self.volume=volumes.pop()
        if managed:
            require(managed["release"]["volume"]==self.volume,"Changed active database mount")
        users=set(docker("ps","--no-trunc","-q","--filter","volume="+
                         (data_mount.get("Name") or self.volume)).split())
        require(users==set(self.ids.values()),"An unexpected service may write this volume")
        port=self.old["catalogue"]["NetworkSettings"]["Ports"]["8091/tcp"]
        require(port==[{"HostIp":"127.0.0.1","HostPort":"8091"}],"Unexpected NGINX upstream")
        quiet_pollers(self.number,set(self.ids.values()))
        disk=int(docker("exec",self.ids["catalogue"],"python","-c",
                        "import shutil; print(shutil.disk_usage('/data').free)"))
        free=shutil.disk_usage(self.state).free
        mem=Path("/proc/meminfo").read_text()
        available=int(re.search(r"MemAvailable:\s+(\d+)",mem)[1])//1024
        swap=int(re.search(r"SwapTotal:\s+(\d+)",mem)[1])//1024
        progress("Logical CPUs",os.cpu_count(),"available RAM MiB",available,"swap MiB",swap,
                 "/data free MiB",disk//MIB,"backup free MiB",free//MIB)
        require(disk>=8192*MIB and free>=2048*MIB,"Insufficient data or backup space")
        require(available>=2048,"Need at least 2 GiB available for a controlled cutover")
        self.image=self.candidate(prepare)
        if self.profile=="bot-only":
            print("Bot-only. Private Telegram menus, no web origin, /health only.")
        material=json.dumps(self.env,sort_keys=True).encode()+config.read_bytes()
        controller=hashlib.sha256(Path(__file__).read_bytes()+WINDOW.encode()).hexdigest()
        self.spec=dict(profile=self.profile,controller=controller,target=self.target,previous=self.previous,image=self.image,ids=self.ids,
                       images={k:r["Image"] for k,r in self.old.items()},volume=self.volume,
                       root=str(self.root),config=hashlib.sha256(material).hexdigest())
        if managed:self.spec["prior_session"]=managed["session"]
        # Recheck the queue after the operator prompt, before stopping anything. The
        # candidate checks it again after the drain. Recovery must be able to process it.
        docker("exec",self.ids["bot"],"python","-c",WINDOW,"identity-quiet" if before_drain else "identity")
        if self.profile=="bot-only":
            self.spec["operating"]=self.storage_policy(setup)
        print("Verified identity, no webhook, one known local poller, payments OFF, original storage and image sources.")
        print(self.previous,"->",self.target,self.image)
        return self.spec


    @contextlib.contextmanager
    def online_snapshot(self):
        with tempfile.NamedTemporaryFile(dir=self.state,prefix=".online-",suffix=".db") as dest:
            docker("run","--rm","--pull=never","--read-only","--network=none","--cap-drop=ALL",
                   "--volumes-from",self.ids["catalogue"]+":ro","--memory=640m","--cpus=0.5",
                   "--tmpfs=/tmp:size=384m,mode=1777,nosuid,nodev","--user=10001","--entrypoint=python",
                   self.image,"-I","-S","-c",ONLINE_BACKUP,out=dest,timeout=180)
            dest.flush()
            os.fsync(dest.fileno())
            path=Path(dest.name)
            snapshot_private(path)
            digest=verify_backup(path)
            yield path,digest

    def snapshot(self,j):
        path=self.state/(j["session"]+"-"+secrets.token_hex(4)+".db")
        with path.open("xb") as dest:
            docker("run","--rm","--pull=never","--read-only","--network=none","--cap-drop=ALL",
                   "--volumes-from",j["release"]["ids"]["catalogue"]+":ro","--memory=640m",
                   "--tmpfs=/tmp:size=384m,mode=1777","--user=10001","--entrypoint=python",
                   j["release"]["image"],"-I","-S","-c",WINDOW,"snapshot",out=dest,timeout=180)
            dest.flush()
            os.fsync(dest.fileno())
        digest=verify_backup(path)
        write(path.with_suffix(".json"),dict(sha256=digest,sha=j["release"]["previous"],phase=j["phase"]))
        progress("Verified private SQLite snapshot",path.name,digest)
        return path.name

    def mark(self,j,phase):
        j["phase"]=phase
        write(self.journal,j)
        progress("TSU",phase)

    def stop(self,ids):
        for kind in ACTORS:
            if kind in ids:
                cid=ids[kind]
                if inspect(cid)["State"]["Running"]:
                    docker("stop","--time","75",cid,timeout=100)
                status=inspect(cid)["State"]
                require(status["Status"] in ("exited","created") and not status["Restarting"],
                        "Unable to fence "+kind)

    def assert_fenced(self,j,allowed=()):
        for cid in j["release"]["ids"].values():
            require(inspect(cid)["State"]["Status"]=="exited","Predecessor restarted")
        quiet_pollers(j["number"],set(allowed))

    def create(self,j,kind):
        diagnostic=kind=="diagnostic"
        trial=kind=="window" or diagnostic
        original="catalogue" if trial else kind
        old=self.old[original]
        settings={k:v for k,v in self.env[original].items()
                  if k not in ("PATH","GPG_KEY","PYTHON_VERSION","PYTHON_SHA256","PYTHON_PIP_VERSION",
                               "PYTHON_SETUPTOOLS_VERSION","PYTHON_GET_PIP_URL","PYTHON_GET_PIP_SHA256")}
        if self.profile=="bot-only":
            settings.update(j.get("release",{}).get("operating",{}))
        settings.update({k:"false" for k in OFF})
        settings["TSU_RELEASE_MODE"]=self.profile
        settings["TSU_TESTED_SHA"]=self.target
        if self.profile=="bot-only":
            settings.update(MINIAPP_URL="",WEBSITE_HOST="")
        settings["PYTHONDONTWRITEBYTECODE"]="1"
        settings["PYTHONUNBUFFERED"]="1"
        if trial:
            settings.update({k:"false" for k in WINDOW_OFF})
            settings.update(STORY_DB="/tmp/window.db",MEDIA_CACHE_DIR="/tmp/cache",
                            MEDIA_CACHE_MAX_MB="64",MEDIA_CACHE_MAX_FILES="2",MEDIA_MIN_FREE_MB="48")
        networks=list(old["NetworkSettings"]["Networks"])
        require(len(networks)==1 and networks[0] not in ("host","none"),"Unexpected network topology")
        options=["--pull=never","--name","tsu-"+j["session"]+"-"+kind,
                 "--label","tsu.session="+j["session"],"--label","tsu.role="+kind,
                 "--network",networks[0],"--restart=no","--user=10001","--read-only","--cap-drop=ALL",
                 "--security-opt=no-new-privileges","--pids-limit=128","--log-driver=json-file",
                 "--log-opt=max-size=5m","--log-opt=max-file=3","--entrypoint=python",
                 "--tmpfs=/tmp:size="+("640m" if trial else "128m")+",mode=1777,nosuid,nodev"]
        if diagnostic:
            options.append("--interactive")
        else:
            options.extend(["--volumes-from",self.ids[original]+(":ro" if trial else ":rw")])
        for host in old["HostConfig"].get("ExtraHosts") or []:
            options.extend(["--add-host",host])
        if trial:
            options.extend(["--cpus=0.75","--memory=1024m"])
            cmd=["-c",WINDOW,"diagnose",j["digest"]] if diagnostic else ["-c",WINDOW,"trial"]
        elif kind=="bot":
            cmd=["-c",WINDOW,"poll"]
        elif kind=="catalogue":
            cmd=["-m","gunicorn","--bind","0.0.0.0:8091","--workers","2","--threads","4",
                 "--timeout","120","app:app"]
        else:
            cmd=["worker.py"]
        if original=="catalogue" and not diagnostic:
            options.extend(["-p","127.0.0.1:8091:8091"])
        if not trial:
            probe={"bot":"python bot_heartbeat.py",
                   "worker":"python -c \"import bot_heartbeat as b; assert b.healthy(max_age=150,service='worker')\"",
                   "catalogue":"python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8091/health',timeout=3)\""}
            options.extend(["--memory="+{"bot":"768m","catalogue":"1024m","worker":"1280m"}[kind],
                            "--cpus="+{"bot":"0.50","catalogue":"0.50","worker":"0.75"}[kind]])
            options.extend(["--health-cmd",probe[kind],"--health-interval=30s","--health-retries=3",
                            "--health-timeout=5s","--health-start-period=60s"])
        with env_file(settings) as (file,descriptors):
            cid=docker("create",*options,"--env-file",file,self.image,*cmd,pass_fds=descriptors)
        require(re.fullmatch("[0-9a-f]{64}",cid),"Container not created")
        j["pending"][kind]=cid
        if not diagnostic:
            write(self.journal,j)
        item=inspect(cid)
        e=env_of(item)
        require(item["Image"]==self.image and all(e.get(k)==v for k,v in settings.items()),
                "Runtime environment or image changed")
        if diagnostic:
            require(not item["HostConfig"].get("PortBindings") and not item["HostConfig"].get("VolumesFrom")
                    and not any(m["Destination"].startswith("/data") for m in item["Mounts"]),
                    "Diagnostic must have no production data mount or published port")
        else:
            mount,=[m for m in item["Mounts"] if m["Destination"]=="/data"]
            require(mount["Source"]==self.volume and mount["RW"]== (not trial),"Volume mismatch")
        payment_guard(e)
        return cid

    def cold_copy(self,j,session):
        name=j.get("snapshot","")
        require(j.get("session")==session and re.fullmatch(session+r"-[0-9a-f]{8}\.db",name),
                "Invalid snapshot reference")
        path=self.state/name
        meta=path.with_suffix(".json")
        snapshot_private(path)
        snapshot_private(meta)
        info=read(meta)
        require(info["sha"]==self.previous and info["phase"]=="stopped"
                and 0<path.stat().st_size<320*MIB and verify_backup(path)==info["sha256"],
                "Snapshot integrity or version mismatch")
        return path,info["sha256"]

    def baseline(self,prior):
        keys=("root","volume","previous","profile","ids","images","config")
        return (self.target==TARGET and self.profile=="bot-only" and prior.get("target")==BASE
                and prior.get("controller")==BASE_CONTROL and self.previous==PREVIOUS
                and all(k in prior and prior[k]==self.spec[k] for k in keys))

    def last_snapshot(self):
        """The old image's verified data can bootstrap diagnostics, never acceptance."""
        keys=("root","volume","previous","target","profile","image","ids","images","config")
        receipts=sorted(self.state.glob("*-restored.json"),key=lambda p:p.lstat().st_mtime_ns,reverse=True)
        for receipt in receipts:
            if not re.fullmatch(r"[0-9a-f]{16}-restored\.json",receipt.name):
                continue
            snapshot_private(receipt)
            j=read(receipt)
            if j.get("mode")!="trial" or j.get("phase")!="restored" or not j.get("snapshot"):
                continue
            session=receipt.name[:16]
            prior=j["release"]
            if self.baseline(prior):
                if j.get("observed_live") is not True or j.get("conflict_seen") or j.get("number")!=self.number:
                    continue
                verified_trace(self.state,session,prior,int(time.time()))
            elif any(prior.get(k)!=self.spec.get(k) for k in keys):
                continue
            return self.cold_copy(j,session)
        raise Hold("No matching verified restored-trial snapshot. Production unchanged.")

    def verify_observation(self,proof,historical=False):
        spec=proof["release"]
        session=proof.get("session")
        require(not self.journal.exists() and isinstance(session,str) and re.fullmatch("[a-f0-9]{16}",session),
                "Invalid session or incomplete transition")
        require(self.baseline(spec) if historical else spec==self.spec,"Different image or configuration")
        needed=OBSERVATIONS["bot-only"]|{"restored"}
        if historical:
            needed.discard("native-channels")
        events=proof.get("events")
        require(type(events) is list and all(type(e) is str for e in events) and len(events)==len(set(events))
                and needed<=set(events)<=needed|{"protected-media"} and events[-1]=="restored",
                "Incomplete or unexpected native evidence")
        completed=proof.get("completed")
        now=int(time.time())
        require(type(completed) is int and 0<completed<=now and (historical or now-completed<86400),
                "Clock invalid or acceptance expired. Never extend a receipt.")
        path=self.state/(session+"-restored.json")
        snapshot_private(path)
        j=read(path)
        require(j.get("mode")=="trial" and j.get("phase")=="restored" and j.get("observed_live") is True
                and not j.get("conflict_seen") and j.get("release")==spec and j.get("number")==self.number,
                "No matching successful restoration")
        verified_trace(self.state,session,spec,completed)
        snapshot,_=self.cold_copy(j,session)
        if historical:
            progress("Historical 357db3b evidence verified. No transfer of acceptance or validity.")
        else:
            progress("Verified restored journal, exit 0, no OOM and snapshot. Trial valid until",
                     time.strftime("%Y-%m-%d %H:%M:%S UTC",time.gmtime(completed+86400)))
        return snapshot

    def require_storage(self,dbfile,offline=False):
        cfg=self.spec.get("operating",{})
        common=cfg.get("TELEGRAM_VAULT_CHAT_ID")
        require(common and cfg.get("TELEGRAM_VAULT_ENABLED")=="true" and cfg.get("TELEGRAM_ONLY_STORAGE")=="true",
                "A verified authorized private vault is required before approval")
        routes=json.loads(self.env["worker"].get("TELEGRAM_STORY_CHANNELS_JSON") or "{}")
        with contextlib.closing(sqlite3.connect(dbfile.as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
            names={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "managed_vault_routes" in names:
                for sid,channel in db.execute("SELECT story_id,chat FROM managed_vault_routes"):
                    if channel:routes[sid]=channel
                    else:routes.pop(sid,None)
            dest={common,*routes.values()}
            require(len(dest)==1+len(routes),"Overlapping private channels")
            for table in ("managed_publisher_sources","dealer_sources"):
                if table in names:
                    require(not any(c in dest for c, in db.execute("SELECT chat FROM "+table)),
                            "A dealer or publisher cannot be the destination")
        if not offline:
            destinations=sorted(set(routes.values()))
            for i in range(0,len(destinations),25):
                reply=docker("exec","-i",self.ids["bot"],"python","-I","-B","-c",CHANNEL_CHECK,
                             body=json.dumps(destinations[i:i+25]).encode(),timeout=420)
                require(reply=="verified","Unverified dedicated vault")
            self.verified_routes=dest
        else:
            require(dest==self.verified_routes,"Storage changed after preflight")

    def current_trial(self):
        """Read-only. An expired or unrelated proof can never unlock approval."""
        self.confirm_cycles(self.ids["bot"])
        if not os.path.lexists(self.trial):
            return False
        snapshot_private(self.trial)
        receipt=read(self.trial)
        if self.baseline(receipt["release"]):
            self.verify_observation(receipt,historical=True)
        elif receipt["release"]==self.spec and int(time.time())-receipt["completed"]<86400:
            self.verify_observation(receipt)
            progress("No repeat trial needed. No approval or promotion performed.")
            return True
        else:
            progress("New trial needed. Previous receipt expired or configuration differs.")
        return False

    def preserve(self,j,role,cause=None):
        """Run after fencing, before rm. Unknowns stay null, not invented exit codes."""
        cid=j["pending"].get(role)
        session=j["session"]
        require(re.fullmatch("[0-9a-f]{16}",session),"Invalid evidence session")
        controller=j.get("release",{}).get("controller")
        stage=j.get("host_stage","host-create")
        report=dict(kind=role,at=int(time.time()),application=self.target,
                    controller=controller if isinstance(controller,str) and re.fullmatch("[a-f0-9]{64}",controller) else None,
                    stage=stage if stage in PROTOCOL["STAGES"] else "host-recover",exit_code=None,oom_killed=None,
                    exception=None,source=None,line=None)
        if cause:
            report["controller_error"]=failure_fields(cause)
        if cid:
            try:
                state=inspect(cid)["State"]
                if state.get("Status")=="exited" and type(state.get("ExitCode")) is int:
                    report["exit_code"]=state["ExitCode"]
                if type(state.get("OOMKilled")) is bool:
                    report["oom_killed"]=state["OOMKilled"]
            except Exception:
                report["inspect_unavailable"]=True
            try:
                report.update(protocol(transcript(cid)))
            except Exception:
                report["logs_unavailable"]=True
        # A controller exception is not a Python traceback from a killed process.
        if not cid and cause:
            report.update(failure_fields(cause))
        path=self.state/(session+"-"+role+"-evidence.json")
        if path.exists():
            # Recovery must not erase an earlier, more informative report.
            path=self.state/(session+"-"+role+"-"+secrets.token_hex(4)+"-evidence.json")
        try:
            write(path,report)
        except OSError:
            report["write_failed"]=True
            progress("Evidence write failed. Retaining any trial container.")
        progress("TSU evidence",path.name,json.dumps(report,sort_keys=True))
        return report

    @staticmethod
    def removable(report):
        return not any(report.get(k) for k in ("inspect_unavailable","logs_unavailable","write_failed"))

    def diagnose(self):
        require(self.profile=="bot-only" and not self.journal.exists(),"Diagnostic requires idle Bot-only mode")
        j=dict(session=secrets.token_hex(8),mode="diagnose",pending={},release=self.spec,host_stage="host-snapshot")
        temporary=contextlib.ExitStack()
        try:
            if self.previous==BASE:
                source,j["digest"]=temporary.enter_context(self.online_snapshot())
            else:
                source,j["digest"]=self.last_snapshot()
            print("Verified diagnostic snapshot. Production stays online.",flush=True)
            j["host_stage"]="host-create"
            cid=self.create(j,"diagnostic")
            j["host_stage"]="host-start"
            # No terminal, no host port and no production mount. The only stdin is the
            # exact SQLite stream. Docker output is never forwarded to the console.
            with source.open("rb") as db:
                try:
                    docker("start","--attach","--interactive",cid,stdin=db,raw=True,timeout=155)
                except Hold:
                    raise Hold("Diagnostic stopped. See sanitized evidence. Production unchanged.") from None
        finally:
            error=sys.exc_info()[1]
            temporary.close()
            cid=j["pending"].get("diagnostic")
            try:
                if cid:
                    item=inspect(cid)
                    labels=item["Config"]["Labels"]
                    require(labels.get("tsu.session")==j["session"] and labels.get("tsu.role")=="diagnostic",
                            "Refusing to touch unknown diagnostic container")
                    self.stop({"catalogue":cid})
            finally:
                report=self.preserve(j,"diagnostic",sys.exc_info()[1] or error)
            if cid and self.removable(report):
                docker("rm",cid)
        require(self.removable(report) and report.get("diagnostic_ready") and report["exit_code"]==0
                and report["oom_killed"] is False and not report.get("exception")
                and not report.get("conflict") and not report.get("refused"),
                "Startup diagnostic failed. Production unchanged.")
        quiet_pollers(self.number,set(self.ids.values()))
        require(all(healthy(cid,kind,self.previous!=PREVIOUS) for kind,cid in self.ids.items()),
                "Original service unhealthy after diagnosis")
        print("Diagnostic passed. No real polling, no Telegram writes, no acceptance receipt.",flush=True)

    def observe(self,j):
        j["host_stage"]="host-create"
        cid=self.create(j,"window")
        self.assert_fenced(j)
        j["host_stage"]="host-start"
        self.mark(j,"trial")
        docker("start",cid)
        j["host_stage"]="host-monitor"
        end=time.monotonic()+460
        found=set()
        prompted=False
        required=OBSERVATIONS[self.profile]
        while time.monotonic()<end:
            # Inspect first. An exited process can no longer append a late conflict.
            running=inspect(cid)["State"]["Running"]
            log=transcript(cid)
            markers=protocol(log)
            events=set(re.findall(r"^TSU ([a-z-]+)$",log,re.M))
            if markers.get("conflict"):
                j["conflict_seen"]=True
                write(self.journal,j)
                raise Hold("Telegram conflict. Resolve any competing poller before recover.")
            require(not markers.get("exception") and not markers.get("refused"),
                    "Trial refused at "+markers.get("stage","launch")+". See sanitized evidence.")
            require(running,"Trial exited at "+markers.get("stage","launch")+". See sanitized evidence.")
            self.assert_fenced(j,[cid])
            found.update(events)
            challenge=re.search(r"^TSU challenge (tsu_[a-f0-9]{12})$",log,re.M)
            if challenge and not prompted and web_ready():
                print("இப்போது @TamilStoryUniversebot தனிப்பட்ட உரையாடலில் 3 நிமிடத்திற்குள் அனுப்பவும்",flush=True)
                print("/start "+challenge[1],flush=True)
                if self.profile=="bot-only":
                    print("Owner chat-இல் /channels, /integrations, /dealers, /myplan, /my_library, /stories தனித்தனியாக அனுப்பவும்.",flush=True)
                    print("அனுமதியுள்ள பகுதியைச் சோதித்த பின் /finish அனுப்பவும்.",flush=True)
                else:
                    print("பின் Mini App-ஐ புதிதாகத் திறந்து Account → Owner Control Centre → Dealer centre செல்லவும்.",flush=True)
                prompted=True
            if required <= found and prompted and (self.profile!="bot-only" or markers.get("stage")=="complete"):
                self.assert_fenced(j,[cid])
                require(web_ready(),"Maintenance health failed")
                return sorted(found & (required|{"range-response","protected-media"}))
            time.sleep(2)
        raise Hold("Owner acceptance timed out")

    def resume_old(self,j):
        # Never start an old poller until every replacement has been proved stopped.
        capture="window" in j["pending"] or (j.get("mode")=="trial" and j.get("host_stage")=="host-create")
        try:
            for role,cid in j["pending"].items():
                item=inspect(cid)
                require(item["Config"]["Labels"].get("tsu.session")==j["session"] and
                        item["Config"]["Labels"].get("tsu.role")==role,"Unknown replacement container")
                if item["HostConfig"]["RestartPolicy"]["Name"]!="no":
                    docker("update","--restart=no",cid)
            self.stop({("catalogue" if k=="window" else k):v for k,v in j["pending"].items()})
        finally:
            if capture:
                report=self.preserve(j,"window",sys.exc_info()[1])
        if "window" in j["pending"]:
            if (report.get("conflict") or j.get("conflict_seen")) and j["phase"]!="conflict":
                self.mark(j,"conflict")
                raise Hold("Telegram 409. Resolve competing poller before recover.")
            time.sleep(6)
        spec=j["release"]
        old=spec["ids"]
        for kind in reversed(ACTORS):
            cid=old[kind]
            item=inspect(cid)
            require(item["Image"]==spec["images"][kind],"Old image identity changed")
            payment_guard(env_of(item))
            quiet_pollers(j["number"],set(old.values()))
            if not item["State"]["Running"]:
                docker("start",cid)
            wait_for(lambda:healthy(cid,kind,spec["previous"]!=PREVIOUS),kind)
        self.confirm_cycles(old["bot"])
        quiet_pollers(j["number"],set(old.values()))
        require(all(healthy(cid,k,spec["previous"]!=PREVIOUS) for k,cid in old.items()),
                "Original service unhealthy after restoration")
        self.archive(j,"restored")
        if "window" in j["pending"]:
            require(self.removable(report),"Original services restored. Retained trial container for evidence.")
            docker("rm",j["pending"]["window"])
            if j.get("observed_live"):
                require(report["exit_code"]==0 and report["oom_killed"] is False
                        and not report.get("exception") and not report.get("refused"),
                        "Trial ended abnormally. No live receipt issued.")

    def confirm_cycles(self,cid):
        first=pulse(cid)
        wait_for(lambda:pulse(cid)>first,"second independent polling heartbeat",80)
        require(web_ready() and not inspect(cid)["State"]["OOMKilled"],"Service failed after restart")

    def archive(self,j,phase):
        self.mark(j,phase)
        os.replace(self.journal,self.state/(j["session"]+"-"+phase+".json"))

    def begin(self,mode):
        j=dict(session=secrets.token_hex(8),release=self.spec,number=self.number,pending={},mode=mode)
        self.mark(j,"draining")
        return j

    def quiesce(self,j):
        self.stop(self.ids)
        self.assert_fenced(j)
        self.mark(j,"stopped")
        # Let any server-side 25s getUpdates call finish even after a TCP disconnect.
        drained=time.monotonic()
        j["snapshot"]=self.snapshot(j)
        self.mark(j,"backed-up")
        time.sleep(max(0,30-(time.monotonic()-drained)))
        self.assert_fenced(j)

    def rehearse(self):
        for old in (self.trial,self.approval):
            if os.path.lexists(old):
                snapshot_private(old)
                os.replace(old,self.state/("prior-"+secrets.token_hex(8)+"-"+old.name))
        j=self.begin("trial")
        try:
            self.quiesce(j)
            events=self.observe(j)
            j["observed_live"]=True
        finally:
            # No writable mount of the real DB was ever given to the trial.
            self.resume_old(j)
        record=dict(release=self.spec,session=j["session"],events=events+["restored"],completed=int(time.time()))
        if self.profile=="bot-only":
            self.verify_observation(record)
        write(self.trial,record)
        print("Verified",self.profile,"events:",", ".join(events))
        print("Original production restored. Promotion remains disabled.")

    def approve(self):
        snapshot_private(self.trial)
        receipt=read(self.trial)
        if self.profile=="bot-only":
            self.require_storage(self.verify_observation(receipt))
        require(receipt["release"]==self.spec and 0<=time.time()-receipt["completed"]<86400,
                "Require a fresh same-bot trial with this exact image and configuration")
        print("Only approve after checking all real evidence, off-host recovery, change approval and drain.")
        self.confirm("OFFSITE RESTORE VERIFIED AND DRAIN APPROVED")
        self.confirm("APPROVE "+self.target)
        evidence=dict(session=receipt["session"],release=self.spec,time=int(time.time()),offsite=True,drained=True)
        check_evidence(receipt,evidence,self.spec,int(time.time()))
        write(self.approval,evidence)
        print("Local one-use authorization recorded for up to one hour. No deployment started.")

    def confirm(self,text):
        require(sys.stdin.isatty() and input("Type "+text+" > ").strip()==text,"Cancelled before downtime")

    def status(self):
        require(not self.journal.exists(),"Incomplete release. Inspect transition.json and recover.")
        ids,version=self.discover()
        record=self.active_record(version,ids) if self.active.exists() else None
        expected=self.manifest(version)
        for kind,cid in ids.items():
            item=inspect(cid)
            env=env_of(item)
            check_env(env,self.profile)
            if record:
                declared=dict(env)
                self.check_managed(item,kind,record,declared)
                require(env==declared,"Active environment mismatch")
            check_manifest(expected,json.loads(docker("exec",cid,"python","-I","-S","-c",MANIFEST)))
            require(healthy(cid,kind,version!=PREVIOUS),kind+" health failed")
        bot=ids["bot"]
        quiet_pollers(env_of(inspect(bot))["TELEGRAM_BOT_TOKEN"].partition(":")[0], set(ids.values()))
        docker("exec",bot,"python","-c",WINDOW,"identity")
        self.confirm_cycles(bot)
        print("TSU healthy. Two polling heartbeats, DB read, identity and payment guards OK.",version)

    def history_setup(self):
        require(not self.journal.exists() and self.profile=="bot-only" and self.target==TARGET
                and sys.stdin.isatty() and sys.stdout.isatty(),"Interactive verified release required")
        ids,version=self.discover()
        require(version==TARGET,"History needs the approved, active channel release")
        self.active_record(version,ids)
        mode=input("HISTORY = ஒருமுறை அமைப்பு · VERIFY = சேனல் கணக்கு · RECOUNT = Telegram ஒப்பீடு · Enter = முடி > ").strip()
        if mode in ("HISTORY","RECOUNT"):
            script=Path(__file__).with_name("history-setup.sh")
            subprocess.run(["/bin/bash",str(script),str(self.root),TARGET,mode,ids["worker"]],check=True,env=HOST)
        elif mode=="VERIFY":
            chat=input("இணைத்த சேனலின் -100… ID > ").strip()
            require(re.fullmatch(r"-100[1-9][0-9]{0,12}",chat),"Invalid channel")
            code=Path(__file__).with_name("history_report.py").read_text()
            raw=docker("exec","-i","--user=10001",ids["worker"],"python","-B","-c",code,
                       body=chat.encode(),timeout=45)
            report=json.loads(raw)
            def numeric(obj):
                return type(obj) is dict and all(re.fullmatch("[a-z0-9_-]{1,32}",k)
                    and ((type(v) is int and v>=0) or numeric(v)) for k,v in obj.items())
            require(numeric(report),"Unexpected report")
            for field in ("last_check","completed_at"):
                if report[field]:print(field,time.strftime("%Y-%m-%d %H:%M:%S UTC",time.gmtime(report[field])))
            print(json.dumps(report,indent=2))
            print("உள்ளூர் பட்டியல் ஒப்பீடு மட்டும். உண்மையான player சோதனையை தனியாகச் செய்யவும்.")
            require(report["complete"]==1,"History pending or requires review. Counts are provisional.")
            require(not any(report[k]["unresolved_sends"] for k in ("audio","video")),
                    "Inspect uncertain forwards before retrying")
        else:
            require(not mode,"Unknown selection")

    def promote(self):
        snapshot_private(self.trial)
        snapshot_private(self.approval)
        receipt=read(self.trial)
        if self.profile=="bot-only":
            self.require_storage(self.verify_observation(receipt))
        approval=read(self.approval)
        check_evidence(receipt,approval,self.spec,int(time.time()))
        j=self.begin("production")
        try:
            os.replace(self.approval,self.state/(j["session"]+"-consumed.json"))
            self.quiesce(j)
            if self.profile=="bot-only":
                # Validate route separation again on the actual cold cutover DB.
                self.require_storage(self.state/j["snapshot"],offline=True)
            for kind in ACTORS:
                self.create(j,kind)
            self.assert_fenced(j)
            if self.profile=="bot-only":
                # Recheck after draining, before any migration, listener, worker or poll.
                with env_file({"TELEGRAM_BOT_TOKEN":self.token,"TSU_RELEASE_MODE":"bot-only",
                               "PYTHONDONTWRITEBYTECODE":"1"}) as (file,fds):
                    docker("run","--rm","--pull=never","--read-only","--cap-drop=ALL","--user=10001",
                           "--network",next(iter(self.old["bot"]["NetworkSettings"]["Networks"])),
                           "--env-file",file,"--entrypoint=python",self.image,"-c",WINDOW,"identity-quiet",
                           pass_fds=fds,timeout=40)
                self.assert_fenced(j)
            check_evidence(receipt,approval,self.spec,int(time.time()))
            require(self.git("ls-remote","--exit-code","origin","refs/heads/main").split()[0]==self.target,
                    "Main moved during the maintenance window")
            # From this point onward a public request, migration or job may write new data.
            self.mark(j,"exposed")
            for kind in reversed(ACTORS):
                cid=j["pending"][kind]
                self.assert_fenced(j,j["pending"].values())
                docker("start",cid)
                wait_for(lambda:healthy(cid,kind,True),kind)
            self.confirm_cycles(j["pending"]["bot"])
            self.assert_fenced(j,j["pending"].values())
            # No old bot is running. Prove the same replacement survives a restart,
            # then re-check its exclusive poller lease, service health and identity.
            if self.profile=="bot-only":
                bot=j["pending"]["bot"]
                self.stop({"bot":bot})
                time.sleep(30)
                self.assert_fenced(j,j["pending"].values())
                docker("start",bot)
                wait_for(lambda:healthy(bot,"bot",True),"bot restart")
                self.confirm_cycles(bot)
                self.assert_fenced(j,j["pending"].values())
                docker("exec",bot,"python","-c",WINDOW,"identity")
            for kind,cid in j["pending"].items():
                require(healthy(cid,kind,True),"Post-cutover health failed")
                docker("update","--restart=unless-stopped",cid)
            write(self.active,dict(root=str(self.root),ids=j["pending"],sha=self.target,session=j["session"]))
            self.archive(j,"active")
        except BaseException:
            if j["phase"] in ("exposed","active"):
                self.halt(j)
            else:
                self.resume_old(j)
            raise

    def halt(self,j):
        # No rollback over externally observable writes. Reconcile against a NEW snapshot.
        self.mark(j,"reconcile")
        for kind,cid in j["pending"].items():
            item=inspect(cid)
            require(item["Config"]["Labels"].get("tsu.session")==j["session"] and
                    item["Config"]["Labels"].get("tsu.role")==kind and item["Image"]==j["release"]["image"],
                    "Cannot identify release container for reconciliation")
        for cid in j["pending"].values():
            docker("update","--restart=no",cid)
        self.stop(j["pending"])
        self.assert_fenced(j)
        j["later_snapshot"]=self.snapshot(j)
        write(self.journal,j)
        print("Fenced. Review payments, updates, jobs, subscriptions and schema before rollback.")

    def recover(self):
        j=read(self.journal)
        require(j["release"]["root"]==str(self.root),"Wrong release directory")
        if j["phase"]=="conflict":
            self.confirm("SINGLE POLLER "+j["session"])
        if j["mode"]=="production" and j["phase"] in ("exposed","active","reconcile"):
            if j["phase"]!="reconcile" or not j.get("later_snapshot"):
                self.halt(j)
                return
            latest=self.state/j["later_snapshot"]
            require(verify_backup(latest)==read(latest.with_suffix(".json"))["sha256"],"Recovery snapshot changed")
            self.confirm("RECONCILED "+j["session"])
            # The owner has tested the old image against a copy of the CURRENT database.
            # Never copy the older snapshot over live data.
            old=j["release"]
            if old.get("prior_session"):
                write(self.active,dict(ids=old["ids"],root=str(self.root),sha=old["previous"],session=old["prior_session"]))
            elif old.get("previous")==BASE:
                # Original Compose discovery used labels and had no active.json.
                if self.active.exists():
                    require(read(self.active).get("session")==j["session"],"Unexpected active pointer")
                    os.replace(self.active,self.state/(j["session"]+"-retired.json"))
            else:
                write(self.active,dict(ids=old["ids"],root=str(self.root),sha=old["previous"]))
        self.resume_old(j)

    def rollback(self):
        require(not self.journal.exists(),"Recovery already in progress")
        active=read(self.active)
        require(active["root"]==str(self.root) and active.get("session"),"No recorded release")
        j=read(self.state/(active["session"]+"-active.json"))
        require(active["ids"]==j["pending"],"Wrong release")
        self.confirm("FENCE "+active["sha"])
        self.halt(j)


def automation_gate(target,env):
    require(env.get("GITHUB_ACTIONS")=="true" and env.get("GITHUB_REPOSITORY")==REPO
            and env.get("GITHUB_REF_PROTECTED")=="true" and env.get("GITHUB_EVENT_NAME")=="push"
            and env.get("TSU_MAINTENANCE_ENABLED")=="true"
            and env.get("GITHUB_REF")=="refs/tags/tsu-promote-"+target
            and env.get("GITHUB_SHA")==env.get("TSU_CONTROLLER_SHA")==Path(__file__).resolve().parents[1].name
            and env.get("TSU_PRODUCTION_ENABLED")=="true" and env.get("TSU_STAGED_SHA")==target
            and env.get("TSU_APPROVED_SHA")==target and env.get("TSU_VERIFIED_MAIN_SHA")==target,
            "Missing approved-production workflow gates")


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("next","check","prepare","diagnose","window","approve","promote","recover","rollback","status"))
    parser.add_argument("root",type=Path)
    parser.add_argument("--target",default=TARGET)
    parser.add_argument("--profile",choices=PROFILES,default="web")
    args=parser.parse_args()
    if args.mode=="promote":automation_gate(sha(args.target),os.environ)
    state=Path.home()/".local"/"state"/"tsu-same-bot"
    private(state)
    with locked(Path.home()/".tsu-update.lock"):
        r=Release(args.root,state,args.target,args.profile)
        if args.mode in ("recover","rollback","status"):
            return getattr(r,args.mode)()
        if args.mode=="next":
            require(args.profile=="bot-only","Consolidated setup requires Bot-only mode")
            if os.path.lexists(state/"active.json") and r.discover()[1]==TARGET:
                r.status()
                return r.history_setup()
            r.validate(prepare=True,setup=True)
            if r.current_trial():
                if sys.stdin.isatty() and sys.stdout.isatty():
                    choice=input("Enter = நிறுத்து · தனி வெளியீட்டு ஒப்புதல் பெற்றிருந்தால் மட்டும் APPROVE > ")
                    if choice.strip()=="APPROVE":
                        return r.approve()
                return
        elif args.mode=="promote":
            r.validate(True,before_drain=True)
        else:
            r.validate(False,prepare=args.mode=="prepare")
        if args.mode in ("check","prepare"):return
        if args.mode=="approve":return r.approve()
        if args.mode=="diagnose":return r.diagnose()
        if args.mode in ("window","next"):
            if args.profile=="bot-only":
                r.diagnose()
            print("Existing production will be offline for up to 8 minutes plus drain, backup and recovery.")
            print("Require approved downtime, external writers stopped, current verified offsite backup and no other poller.")
            print("Telegram owner test, selected release profile",r.profile)
            r.confirm("WINDOW "+r.target)
            before=r.spec
            require(r.validate(before_drain=True)==before, "Configuration, service or image changed during confirmation")
            return r.rehearse()
        require(args.mode=="promote","Unknown promotion request")
        r.promote()


if __name__=="__main__":
    def interrupted(*_):
        raise KeyboardInterrupt()
    for sig in (signal.SIGHUP,signal.SIGTERM):
        signal.signal(sig,interrupted)
    try:
        main()
    except (Exception,KeyboardInterrupt) as exc:
        print("HOLD",str(exc) if isinstance(exc,Hold) else json.dumps(failure_fields(exc)),
              "Check the local transition journal before retrying.",file=sys.stderr)
        sys.exit(1)
