"""Attach a history reader to an independently verified Compose installation.

This module cannot approve, promote or rewrite a release. Its local binding is only
used by this reader. Every bridge invocation targets the verified full worker ID.
"""
import asyncio
import contextlib
import fcntl
import getpass
import hashlib
import importlib.util
import io
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import warnings

HERE=Path(__file__).resolve().parent
if __package__:
    from . import release as r
else:
    sys.path.insert(0,str(HERE))
    import release as r

ROOT=Path.home()/".local/state/tsu-history"
BINDING=ROOT/"compose-reader.json"
STATE=Path.home()/".local/state/tsu-same-bot"
DOCKER_ID=r"[a-f0-9]{64}"
SOURCE=r"-100[1-9][0-9]{0,12}"
COMMANDS={"bot":["python","bot.py"],"worker":["python","worker.py"],
          "catalogue":["gunicorn","--bind","0.0.0.0:8091","--workers","2","--threads","4","--timeout","120","app:app"]}
CRITICAL=("TELEGRAM_BOT_TOKEN","APP_SECRET","OWNER_TELEGRAM_ID","ADMIN_TELEGRAM_ID",
          "STORY_DB","MEDIA_ROOT","TSU_RELEASE_MODE","TELEGRAM_VAULT_ENABLED","TELEGRAM_VAULT_CHAT_ID",
          "TELEGRAM_ONLY_STORAGE","TELEGRAM_STORY_CHANNELS_JSON","TELEGRAM_VAULT_SOURCES_JSON",
          "LOCAL_BOT_API_URL","TSU_TESTED_SHA",*r.OFF)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


@contextlib.contextmanager
def stable_release():
    # Reader status and metadata commits can overlap. An update needs the exclusive lock.
    fd=os.open(Path.home()/".tsu-update.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        try:fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
        except BlockingIOError:raise r.Hold("Another update is running") from None
        guard()
        yield
    finally:
        os.close(fd)


def guard():
    r.require(not os.path.lexists(STATE/"transition.json"),"Release transition in progress")


def check_item(item,root,cid,declared):
    cfg=item["Config"]
    labels=cfg["Labels"]
    role=labels.get("com.docker.compose.service")
    project=labels.get("com.docker.compose.project","")
    state=item["State"]
    r.require(role in COMMANDS and re.fullmatch("[a-z0-9][a-z0-9_-]*",project)
              and labels.get("com.docker.compose.project.working_dir")==str(root)
              and labels.get("com.docker.compose.oneoff","").lower()=="false"
              and item["Id"]==cid and re.fullmatch(DOCKER_ID,cid),"Unexpected Compose service")
    r.require(state["Running"] and not state["Restarting"] and not state["OOMKilled"]
              and not state["Paused"] and state.get("Health",{}).get("Status")=="healthy",
              role+" is not healthy")
    r.require(not cfg.get("Entrypoint") and cfg["Cmd"]==COMMANDS[role] and cfg["WorkingDir"]=="/app"
              and cfg["User"] in ("appuser","10001","10001:10001")
              and not item["HostConfig"]["Privileged"],"Unexpected "+role+" runtime")
    image=item["Image"]
    r.require(re.fullmatch("sha256:"+DOCKER_ID,image)
              and labels.get("com.docker.compose.image",image)==image
              and labels.get("org.opencontainers.image.revision",r.TARGET)==r.TARGET,"Unexpected image identity")
    mounts=[m for m in item["Mounts"] if (m["Type"],m["Destination"])!=("tmpfs","/tmp")]
    r.require(len(mounts)==1 and mounts[0]["Destination"]=="/data" and mounts[0]["RW"]
              and mounts[0]["Type"] in ("volume","bind"),"Unverified data mount")
    env=r.env_of(item)
    r.check_env(env,"bot-only")
    r.require(env.get("TSU_RELEASE_MODE")=="bot-only" and env.get("TELEGRAM_VAULT_ENABLED")=="true"
              and env.get("TSU_TESTED_SHA","") in ("",r.TARGET),"Bot-only, vault or SHA mismatch")
    r.require(all(value is not None and env.get(key)==value for key,value in declared.items()),
              "Compose configuration differs from running "+role)
    r.require(all(declared.get(k)==env.get(k) for k in CRITICAL if k not in ("STORY_DB","MEDIA_ROOT")),
              "Undeclared bot or storage configuration")
    return role,project,mounts[0],env


def verify(root):
    guard()
    rel=r.Release(root,STATE,profile="bot-only")
    r.require(rel.git("remote","get-url","origin").removesuffix(".git") in
              ("https://github.com/"+r.REPO,"git@github.com:"+r.REPO) and
              rel.git("rev-parse","--show-toplevel")==str(root) and
              rel.git("rev-parse",r.TARGET+"^{commit}")==r.TARGET,"Unexpected repository or missing application commit")
    config=root/".env"
    r.require(config.is_file() and not config.is_symlink() and config.stat().st_mode & 0o077==0,
              "Protect the existing .env as a private file")
    compose=root/"compose.yaml"
    r.require(compose.is_file() and not compose.is_symlink(),"Missing Compose configuration")
    # Inspect actual Compose labels and runtime sources, never infer a version from a tag or release receipt.
    cids=r.docker("ps","--no-trunc","-q","--filter","label=com.docker.compose.project.working_dir="+str(root)).split()
    r.require(len(cids)==3 and all(re.fullmatch(DOCKER_ID,c) for c in cids),
              "Expected exactly one bot, worker and catalogue in this Compose directory")
    declared=json.loads(r.docker("compose","-f",str(compose),"--env-file",str(config),
                                  "--profile","telegram","config","--format","json"))["services"]
    manifest=rel.manifest(r.TARGET)
    ids={}
    images={}
    projects=set()
    volumes=set()
    identities=set()
    numbers=set()
    for cid in cids:
        item=r.inspect(cid)
        role=item["Config"]["Labels"].get("com.docker.compose.service")
        r.require(role in r.ACTORS and role not in ids,"Unexpected TSU replica")
        kind,project,mount,env=check_item(item,root,cid,declared[role]["environment"])
        ids[kind]=cid
        images[kind]=item["Image"]
        projects.add(project)
        volumes.add((mount["Source"],mount.get("Name")))
        identities.add(digest({key:env.get(key) for key in CRITICAL}))
        numbers.add(env["TELEGRAM_BOT_TOKEN"].split(":")[0])
        info=json.loads(r.docker("image","inspect",images[kind]))[0]
        r.require(info["Id"]==images[kind] and info["Os"]=="linux" and info["Architecture"]=={"aarch64":"arm64","x86_64":"amd64"}[os.uname().machine]
                  and (info["Config"].get("Labels") or {}).get("org.opencontainers.image.revision",r.TARGET)==r.TARGET,
                  "Unexpected "+kind+" image")
        actual=json.loads(r.docker("exec",cid,"python","-I","-S","-B","-c",r.MANIFEST))
        r.check_manifest(manifest,actual)
    r.require(len(projects)==len(identities)==len(volumes)==1 and set(ids)==set(r.ACTORS),
              "Mixed TSU project, storage or identity")
    path,name=volumes.pop()
    users=r.docker("ps","--no-trunc","-q","--filter","volume="+(name or path)).split()
    r.require(set(users)==set(ids.values()),"Unexpected writer on TSU storage")
    r.quiet_pollers(numbers.pop(),set(ids.values()))
    guard()
    return dict(root=str(root),target=r.TARGET,ids=ids,images=images,project=projects.pop(),
                storage=digest([path,name]),configuration=identities.pop(),
                bridge=manifest["history_bridge.py"],reader=manifest["history_reader.py"])


# Run only in the pinned worker. The user session and API credentials stay on the host.
WORKER_CHECK=r"""
import hashlib,os,pathlib,sys
p=pathlib.Path("/app/history_bridge.py")
db=pathlib.Path("/data/store.db")
if p.is_symlink() or not db.is_file() or db.is_symlink() or db.stat().st_size==0:raise ValueError()
data=p.read_bytes()
if hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()!=sys.argv[1]:raise ValueError()
if os.environ["STORY_DB"]!=str(db) or os.environ["TSU_RELEASE_MODE"]!="bot-only":raise ValueError()
sys.path.insert(0,"/app")
"""


BRIDGE="exec(compile(data,str(p),'exec'),{'__name__':'__main__'})\n"


def execute(record,code,payload):
    guard()
    cid=record["ids"]["worker"]
    r.require(re.fullmatch(DOCKER_ID,cid) and re.fullmatch("[a-f0-9]{40}",record["bridge"]),"Invalid worker binding")
    raw=json.dumps(payload,ensure_ascii=False).encode()
    r.require(len(raw)<512*1024,"Oversize metadata page")
    reply=r.docker("exec","-i","--user=10001",cid,"python","-I","-B","-c",WORKER_CHECK+code,
                   record["bridge"],body=raw,timeout=90)
    return json.loads(reply)


def report(record,online=False):
    # Load only the existing read-only aggregate functions. A manual install has no TSU_TESTED_SHA marker.
    library=(HERE/"history_report.py").read_text()
    code="import types\nstats=types.ModuleType('stats')\nexec("+repr(library)+",stats.__dict__)\n"
    code+=(HERE/"compose_probe.py").read_text()
    try:
        return execute(record,code,dict(chat=record["source"],online=online))
    except r.Hold:
        raise r.Hold("Check worker, connected source, owner access and private vault permissions") from None


def display(row):
    def number(n):
        r.require(type(n) is int and n>=0,"Invalid report")
        return str(n)
    if row["last_check"]:
        print("கடைசிச் சோதனை",time.strftime("%Y-%m-%d %H:%M:%S UTC",time.gmtime(row["last_check"])))
    else:
        print("முதல் பக்கத்திற்குக் காத்திருக்கிறது. இதுவரை உள்ள கணக்கு இறுதியானது அல்ல.")
    print("பட்டியல்", "முடிந்தது" if row["complete"] else "இன்னும் உறுதியாகவில்லை",
          "· பார்த்த செய்திகள்",number(row["scanned_messages"]),
          "· செய்தி ID",number(row["cursor"]),"/",number(row["ceiling"]),flush=True)
    for kind in ("audio","video"):
        x=row[kind]
        values=(("கண்டவை","detected"),("தனி எண்கள்","indexed"),("கடைசி","latest"),("விடுபட்டவை","missing"),
                ("நகல்","duplicates"),("ஆய்வு","held"),("சேமித்தவை","imported"),("இயக்கத் தகுதி","playable"))
        print(kind," · ".join(label+" "+number(x[key]) for label,key in values),flush=True)
        for label,key in (("முதல் இடைவெளிகள்","gaps"),("மீண்டும் வரும் எண்கள்","repeats")):
            if x[key]:
                r.require(len(x[key])<=8 and all(re.fullmatch("[0-9]{1,7}(?:–[0-9]{1,7})?",v) for v in x[key]),
                          "Invalid episode range")
                print(label,", ".join(x[key]),flush=True)
    if row["review_required"]:print("அணுகல் அல்லது Telegram காத்திருப்பு நேரத்தை /channels வழியாகப் பார்க்கவும்.",flush=True)


def binding():
    r.snapshot_private(BINDING)
    record=r.read(BINDING)
    r.require(record.get("target")==r.TARGET and re.fullmatch(SOURCE,record["source"]),"Invalid history binding")
    with stable_release():
        r.require(verify(Path(record["root"]))=={k:v for k,v in record.items() if k!="source"},
                  "Compose identity changed. Re-run verified setup.")
    return record


def launch(mode):
    record=binding()
    path=ROOT/("reader-"+r.TARGET+".py")
    r.snapshot_private(path)
    content=path.read_bytes()
    r.require(hashlib.sha1(b"blob "+str(len(content)).encode()+b"\0"+content).hexdigest()==record["reader"],
              "Reader source changed")
    login=mode=="--login"
    def bridge(actor,op,**request):
        r.require(op in ("next","wait","page"),"Unknown reader operation")
        with stable_release():
            return execute(record,BRIDGE,
                           dict(request,actor=actor,op=op))
    r.require(not (ROOT/"reader.lock").is_symlink(),"Reader lock is not private")
    with r.locked(ROOT/"reader.lock"):
        for name in ("application.json","owner.session","owner.session-journal","owner.session-shm","owner.session-wal"):
            if os.path.lexists(ROOT/name):r.snapshot_private(ROOT/name)
        r.require(login or (ROOT/"owner.session").is_file(),"Owner login required")
        r.require(not login or (sys.stdin.isatty() and sys.stderr.isatty()),"Use an interactive private SSH terminal")
        warnings.simplefilter("error",getpass.GetPassWarning)
        logging.disable(logging.CRITICAL)
        spec=importlib.util.spec_from_file_location("tsu_authorized_history",path)
        reader=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reader)
        # Use the exact application scanner and user verification, injecting only the verified Compose transport.
        reader.bridge=bridge
        sys.argv=[str(path),mode]
        with contextlib.redirect_stdout(io.StringIO()):
            asyncio.run(reader.main())
    if login:print("Telegram owner verified.",flush=True)


def setup(root,chat):
    r.require(re.fullmatch(SOURCE,chat),"Invalid channel ID")
    with stable_release():
        record=verify(root)
        record["source"]=chat
        print("Compose bot, worker, catalogue and application manifest verified",r.TARGET,flush=True)
        info=report(record,True)
        print("Bot identity, source rights and configured vault verified.",flush=True)
        display(info)
        if os.path.lexists(BINDING):
            r.snapshot_private(BINDING)
            old=r.read(BINDING)
            r.require(all(old.get(k)==record[k] for k in ("target","root","storage","configuration","project")),
                      "Existing reader belongs to a different deployment")
        r.write(BINDING,record)
    subprocess.run(["/bin/bash",str(HERE/"history-setup.sh"),str(root),r.TARGET,"COMPOSE",record["ids"]["worker"]],
                   env=r.HOST,check=True)
    print("Reader service started. Ctrl+C stops only this progress display.",flush=True)
    previous=None
    for _ in range(60):
        with stable_release():
            info=report(record)
        stamp=(info.get("last_check"),info["complete"],info["review_required"])
        if previous!=stamp:display(info)
        previous=stamp
        if info["complete"] or info["review_required"]:break
        time.sleep(5)
    if not info["complete"]:print("Scan pending. /channels → Connected Channels → புதுப்பி",flush=True)


def main():
    os.umask(0o077)
    r.HOST["GIT_NO_REPLACE_OBJECTS"]="1"
    r.require(os.getuid()!=0 and os.uname().machine=="aarch64","Use the Oracle ARM64 Docker owner")
    r.private(ROOT)
    r.require(ROOT.resolve()==ROOT,"Unexpected history directory")
    if len(sys.argv)==4 and sys.argv[1]=="setup":
        with r.locked(ROOT/"compose-install.lock"):
            setup(Path(sys.argv[2]).resolve(),sys.argv[3])
    elif sys.argv[1:] in (["--login"],["--run"]):
        launch(sys.argv[1])
    else:raise r.Hold("Unknown reader operation")


if __name__=="__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except r.Hold as exc:
        sys.exit("HOLD "+str(exc))
    except Exception:
        sys.exit("HOLD Check private Telegram login, owner, Compose configuration or reader service.")
