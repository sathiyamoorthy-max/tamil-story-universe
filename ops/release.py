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
BASE = "1e8a08b9d4ad233a0799d3927c44bfc40e982a00"
TARGET = "c7dff708f3ffa7df96d39965fe08d1bb6ea49f77"
PROFILES = ("web","bot-only")
OBSERVATIONS = {
    "web": {"signed-login","owner-panel","library","owner-reply"},
    "bot-only": {"owner-reply","native-dealers","native-stories","native-plan","native-library","native-finish"},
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
    st=path.lstat()
    require(path.is_file() and not path.is_symlink() and st.st_uid==os.getuid()
            and st.st_nlink==1 and st.st_mode & 0o077==0,"Unsafe private snapshot or receipt")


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
        if self.active.exists():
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
        return ids,PREVIOUS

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
            base=self.verify_image("tsu-candidate:"+BASE[:7],BASE)
            content=self.overlay()
            print("Creating a local Python-only layer on the verified 1e8a08b image.",flush=True)
            result=docker("build","--quiet","--pull=false","--network=none","-",body=content,timeout=300)
            ident=result.splitlines()[-1]
            require(re.fullmatch(r"sha256:[0-9a-f]{64}",ident),"Docker did not return an image ID")
            new=self.verify_image(ident,self.target)
            layers=base["RootFS"]["Layers"]
            require(layers and new["RootFS"]["Layers"][:-1]==layers,"Unexpected base image layers")
            require(not docker("image","ls","-q",tag),"Candidate appeared during build")
            docker("tag",ident,tag)
        return self.verify_image(tag,self.target)["Id"]

    def validate(self, promotion=False, prepare=False, before_drain=False):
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
        ref="refs/heads/"+("main" if promotion else BRANCH)
        head=self.git("ls-remote","--exit-code","origin",ref).split()[0]
        require(head==self.target,"Requested revision is not the exact approved remote head")
        self.git("merge-base","--is-ancestor",self.previous,self.target)
        before=self.manifest(self.previous)
        require(self.git("hash-object","compose.yaml") in {self.git("rev-parse",r+":compose.yaml")
                for r in (PREVIOUS,self.target)}, "Review unexpected Compose configuration")
        configured=json.loads(docker("compose","-f",str(self.root/"compose.yaml"),"--env-file",str(config),
                                     "--profile","telegram","config","--format","json"))["services"]
        self.old={k:inspect(cid) for k,cid in self.ids.items()}
        self.env={k:env_of(r) for k,r in self.old.items()}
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
                    for k in ("TELEGRAM_BOT_TOKEN","MINIAPP_URL","APP_SECRET")),
                    "Check existing identity and Mini App settings in .env")
            require(all(v is not None and e.get(key)==v for key,v in declared.items()
                        if not (self.previous!=PREVIOUS and key in OFF)),
                    "Existing .env differs from the running service. Review configuration first.")
            require(all(e.get(key)==self.env["bot"].get(key) for key in
                        ("TELEGRAM_BOT_TOKEN","APP_SECRET","MINIAPP_URL")) and owner(e)==owner(self.env["bot"]),
                    "Configuration differs between services")
            expected={"bot":"bot.py","worker":"worker.py","catalogue":"app:app"}[kind]
            require(not item["Config"].get("Entrypoint") and item["Config"]["Cmd"][-1]==expected,
                    "Unexpected command in production service")
            require(item["HostConfig"]["RestartPolicy"]["Name"] in ("unless-stopped","no",""),
                    "Unsafe automatic restart policy")
            require(healthy(self.ids[kind],kind,self.previous!=PREVIOUS),"Previous service unhealthy")
            networks=list(item["NetworkSettings"]["Networks"])
            require(len(networks)==1 and networks[0] not in ("host","none"),"Unexpected network topology")
            if self.previous==PREVIOUS:
                label=item["Config"]["Labels"]["com.docker.compose.project"]
                require(not project or project==label,"Mixed production projects")
                project=label
            mounts=item["Mounts"]
            require(len(mounts)==1 and mounts[0]["Destination"]=="/data" and mounts[0]["RW"] and
                    mounts[0]["Type"] in ("volume","bind"),"Unreviewed storage layout")
            volumes.add(mounts[0]["Source"])
            check_manifest(before,json.loads(docker("exec",item["Id"],"python","-I","-S","-c",MANIFEST)))
        require(len({tuple(r["NetworkSettings"]["Networks"]) for r in self.old.values()})==1,
                "Mixed production networks")
        require(len(volumes)==1,"Services do not share one database volume")
        self.volume=volumes.pop()
        users=set(docker("ps","--no-trunc","-q","--filter","volume="+
                         (self.old["bot"]["Mounts"][0].get("Name") or self.volume)).split())
        require(users==set(self.ids.values()),"An unexpected service may write this volume")
        port=self.old["catalogue"]["NetworkSettings"]["Ports"]["8091/tcp"]
        require(port==[{"HostIp":"127.0.0.1","HostPort":"8091"}],"Unexpected NGINX upstream")
        quiet_pollers(self.number,set(self.ids.values()))
        docker("exec",self.ids["catalogue"],"python","-c",
               "import shutil; assert shutil.disk_usage('/data').free >= 8*1024**3")
        require(shutil.disk_usage(self.state).free>=2*1024**3,"Insufficient private backup space")
        require(int(re.search(r"MemAvailable:\s+(\d+)",Path("/proc/meminfo").read_text())[1])>=2048*1024,
                "Need at least 2 GiB available for a controlled cutover")
        self.image=self.candidate(prepare)
        if self.profile=="bot-only":
            print("Bot-only. Private Telegram menus, no web origin, /health only.")
            if self.env["bot"].get("TELEGRAM_VAULT_ENABLED")!="true":
                print("Vault OFF. Media intake and delivery unavailable until an authorized private vault is configured.")
        material=json.dumps(self.env,sort_keys=True).encode()+config.read_bytes()
        controller=hashlib.sha256(Path(__file__).read_bytes()+WINDOW.encode()).hexdigest()
        self.spec=dict(profile=self.profile,controller=controller,target=self.target,previous=self.previous,image=self.image,ids=self.ids,
                       images={k:r["Image"] for k,r in self.old.items()},volume=self.volume,
                       root=str(self.root),config=hashlib.sha256(material).hexdigest())
        # Recheck the queue after the operator prompt, before stopping anything. The
        # candidate checks it again after the drain. Recovery must be able to process it.
        docker("exec",self.ids["bot"],"python","-c",WINDOW,"identity-quiet" if before_drain else "identity")
        print("Verified identity, no webhook, one known local poller, payments OFF, original storage and image sources.")
        print(self.previous,"->",self.target,self.image)
        return self.spec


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
        settings.update({k:"false" for k in OFF})
        settings["TSU_RELEASE_MODE"]=self.profile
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

    def last_snapshot(self):
        """Reuse the last matching cold trial snapshot, never copy live SQLite files."""
        keys=("root","volume","previous","target","profile","image")
        receipts=sorted(self.state.glob("*-restored.json"),key=lambda p:p.lstat().st_mtime_ns,reverse=True)
        for receipt in receipts:
            if not re.fullmatch("[0-9a-f]{16}-restored.json",receipt.name):
                continue
            snapshot_private(receipt)
            j=read(receipt)
            if (j.get("mode")!="trial" or j.get("phase")!="restored" or not j.get("snapshot")
                    or any(j["release"].get(k)!=self.spec[k] for k in keys)):
                continue
            session=receipt.name[:16]
            name=j["snapshot"]
            require(j["session"]==session and re.fullmatch(session+r"-[0-9a-f]{8}\.db",name),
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
        raise Hold("No matching verified restored-trial snapshot. Production unchanged.")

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
        try:
            source,j["digest"]=self.last_snapshot()
            print("Verified previous cold snapshot. Production stays online.",flush=True)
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
                    print("Owner chat-இல் /dealers, /myplan, /my_library, /stories தனித்தனியாக அனுப்பவும்.",flush=True)
                    print("அனுமதியுள்ள பகுதியைச் சோதித்த பின் /finish அனுப்பவும்.",flush=True)
                else:
                    print("பின் Mini App-ஐ புதிதாகத் திறந்து Account → Owner Control Centre → Dealer centre செல்லவும்.",flush=True)
                prompted=True
            if required <= found and prompted:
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
        self.trial.unlink(missing_ok=True)
        self.approval.unlink(missing_ok=True)
        j=self.begin("trial")
        try:
            self.quiesce(j)
            events=self.observe(j)
            j["observed_live"]=True
        finally:
            # No writable mount of the real DB was ever given to the trial.
            self.resume_old(j)
        record=dict(release=self.spec,session=j["session"],events=events+["restored"],completed=int(time.time()))
        write(self.trial,record)
        print("Verified",self.profile,"events:",", ".join(events))
        print("Original production restored. Promotion remains disabled.")

    def approve(self):
        receipt=read(self.trial)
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
        for kind,cid in ids.items():
            check_env(env_of(inspect(cid)),self.profile)
            require(healthy(cid,kind,version!=PREVIOUS),kind+" health failed")
        bot=ids["bot"]
        quiet_pollers(env_of(inspect(bot))["TELEGRAM_BOT_TOKEN"].partition(":")[0], set(ids.values()))
        docker("exec",bot,"python","-c",WINDOW,"identity")
        self.confirm_cycles(bot)
        print("TSU healthy. Two polling heartbeats, DB read, identity and payment guards OK.",version)

    def promote(self):
        receipt=read(self.trial)
        approval=read(self.approval)
        check_evidence(receipt,approval,self.spec,int(time.time()))
        j=self.begin("production")
        try:
            os.replace(self.approval,self.state/(j["session"]+"-consumed.json"))
            self.quiesce(j)
            for kind in ACTORS:
                self.create(j,kind)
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
            write(self.active,dict(ids=j["release"]["ids"],root=str(self.root),sha=j["release"]["previous"]))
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
    parser.add_argument("mode",choices=("check","prepare","diagnose","window","approve","promote","recover","rollback","status"))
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
        r.validate(args.mode=="promote",prepare=args.mode=="prepare")
        if args.mode in ("check","prepare"):return
        if args.mode=="approve":return r.approve()
        if args.mode=="diagnose":return r.diagnose()
        if args.mode=="window":
            if args.profile=="bot-only":
                r.diagnose()
            print("Existing production will be offline for up to 8 minutes plus drain, backup and recovery.")
            print("Require approved downtime, external writers stopped, current verified offsite backup and no other poller.")
            print("Telegram owner test, selected release profile",r.profile)
            r.confirm("WINDOW "+r.target)
            before=r.spec
            require(r.validate(before_drain=True)==before, "Configuration, service or image changed during confirmation")
            return r.rehearse()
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
