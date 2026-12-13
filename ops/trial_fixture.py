"""Disposable hosted Linux integration. No credentials, live calls, real image tags or approvals."""
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import os
import sys
import tempfile

from ops import release as r
from ops.test_native import ENV
import store


# Inject only in the disposable runtime. Fail closed even if a test attempts another URL.
TRANSPORT = r'''
import io, json, os, sys, time
import gateway
def local_only(event,args):
    if event=="socket.connect" and args[1][0]!="127.0.0.1":
        raise PermissionError()
sys.addaudithook(local_only)
def fake(req, timeout):
    method=req.full_url.split("/")[-1]
    if method=="getMe":
        result={"username":"TamilStoryUniversebot","id":123456,"is_bot":True}
    elif method=="getWebhookInfo":
        result={"url":"","pending_update_count":int(os.getenv("FIXTURE_PENDING","0"))}
    elif method=="getUpdates" and sys.argv[1]=="trial":
        assert json.loads(req.data)=={"limit":1,"timeout":5}
        time.sleep(3)
        result=[{"update_id":7,"message":{"chat":{"type":"private","id":1},
                 "from":{"id":1},"text":"private-fixture-message"}}]
    else:
        raise AssertionError()
    return io.BytesIO(json.dumps({"ok":True,"result":result}).encode())
gateway.request=fake
'''

SERVICE = '''
import sys, time, signal, http.server, bot_heartbeat
signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
if sys.argv[1]=="catalogue":
    class Health(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
    http.server.HTTPServer(("0.0.0.0",8091),Health).serve_forever()
while True:
    if sys.argv[1]=="bot":
        bot_heartbeat.mark()
    if sys.argv[1]=="worker":bot_heartbeat.mark(service="worker")
    time.sleep(.3)
'''


def fixture_image(tmp,release):
    # Copy pinned sources and pure runtime dependencies into a disposable CI-only filesystem.
    # No changes to the actual command, limits, mount layout, networking or window script.
    app=tmp/"app"
    app.mkdir()
    r.run(sys.executable,"-m","pip","install","--target",str(app),"--only-binary=:all:",
          "-r","requirements.txt",timeout=120)
    for name,blob in release.manifest(r.TARGET).items():
        (app/name).write_bytes(r.run("git","cat-file","blob",blob,raw=True))
    (app/"sitecustomize.py").write_text(TRANSPORT)
    for p in [app,*app.rglob("*")]:
        p.chmod(0o755 if p.is_dir() else 0o644)
    cid=r.docker("create","--pull=never","python:3.12-slim","python","-c","pass")
    try:
        r.docker("cp",str(app),cid+":/app")
        return r.docker("commit","--change","WORKDIR /app",cid)
    finally:
        r.docker("rm",cid)


def exercise(tmp):
    dbdir=tmp/"data"
    dbdir.mkdir(mode=0o755)
    dbdir.chmod(0o755)
    dbfile=dbdir/"store.db"
    with patch.dict(os.environ,ENV,clear=True),closing(store.connect(dbfile)) as db:
        store.init(db)
        db.commit()
    dbfile.chmod(0o644)
    original=dbfile.read_bytes()
    a=r.Release(Path.cwd(),tmp,profile="bot-only")
    a.image=fixture_image(tmp,a)
    a.ids={}
    a.env={k:dict(ENV,PYTHONPATH="/app",OPAQUE="x = $ word") for k in r.ACTORS}
    a.previous=r.BASE
    a.number="123456"
    a.volume=str(dbdir)
    try:
        for kind in r.ACTORS:
            port=["-p","127.0.0.1:8091:8091"] if kind=="catalogue" else []
            with r.env_file(a.env[kind]) as (file,fds):
                cid=r.docker("create","--pull=never","--network=bridge","--env-file",file,
                             "--volume",a.volume+":/data",*port,a.image,"python","-c",SERVICE,kind,
                             pass_fds=fds)
            a.ids[kind]=cid
            r.docker("start",cid)
            r.wait_for(lambda:r.healthy(cid,kind,True),kind,15)
        a.old={k:r.inspect(cid) for k,cid in a.ids.items()}
        bot=a.ids["bot"]
        assert "TSU identity" in r.docker("exec",bot,"python","-c",r.WINDOW,"identity-quiet")
        try:
            r.docker("exec","--env","FIXTURE_PENDING=1",bot,"python","-c",r.WINDOW,"identity-quiet")
            raise AssertionError("Pre-drain queue guard failed open")
        except r.Hold as exc:
            assert "pending-updates" in str(exc)
        a.spec=dict(operating=r.operating_settings(ENV,ENV["TELEGRAM_VAULT_CHAT_ID"]),ids=a.ids,images={k:a.image for k in a.ids},image=a.image,profile=a.profile,
                    root=str(a.root),volume=a.volume,target=a.target,previous=a.previous)
        # Assert the actual created containers without replacing any Docker command.
        create=a.create
        def checked(j,kind):
            cid=create(j,kind)
            item=r.inspect(cid)
            flags=item["HostConfig"]
            env=r.env_of(item)
            assert item["Config"]["User"]=="10001" and flags["ReadonlyRootfs"]
            assert flags["Memory"]==1024*r.MIB and flags["NanoCpus"]==750000000
            assert flags["PidsLimit"]==128 and "640m" in flags["Tmpfs"]["/tmp"]
            assert flags["RestartPolicy"]["Name"]=="no" and "ALL" in flags["CapDrop"]
            assert env["STORY_DB"]=="/tmp/window.db" and env["OPAQUE"]=="x = $ word"
            assert env["TELEGRAM_ONLY_STORAGE"]=="true" and env["MEDIA_CACHE_DIR"]=="/tmp/cache"
            assert env["TSU_RELEASE_MODE"]=="bot-only" and not env["MINIAPP_URL"]
            assert all(env[k]=="false" for k in (*r.OFF,*r.WINDOW_OFF))
            if kind=="window":
                assert flags["PortBindings"]["8091/tcp"]==[{"HostIp":"127.0.0.1","HostPort":"8091"}]
            else:
                assert not item["Mounts"] and not flags["PortBindings"]
            return cid
        a.create=checked
        try:
            a.rehearse()
            raise AssertionError("Unrelated update was accepted")
        except r.Hold as exc:
            assert "validate-owner" in str(exc)
        report=r.read(next(tmp.glob("*-window-evidence.json")))
        assert report["exit_code"]==1 and report["oom_killed"] is False
        assert report["exception"]=="RuntimeError" and report["source"]=="window.py" and report["line"]>0
        assert "private-fixture-message" not in str(report)
        assert not a.journal.exists() and not a.trial.exists()
        starts={k:r.inspect(cid)["State"]["StartedAt"] for k,cid in a.ids.items()}
        a.diagnose()
        a.env["catalogue"]["FIXTURE_PENDING"]="1"
        try:
            a.diagnose()
            raise AssertionError("Queue check failed open")
        except r.Hold:
            pass
        reports=[r.read(p) for p in tmp.glob("*-diagnostic-evidence.json")]
        assert sorted(d["stage"] for d in reports)==["diagnostic-ready","pending-updates"]
        assert not a.journal.exists() and not a.trial.exists() and not a.approval.exists()
        assert starts=={k:r.inspect(cid)["State"]["StartedAt"] for k,cid in a.ids.items()}
        assert all(r.healthy(cid,k,True) for k,cid in a.ids.items())
        # Simulate a new update arriving while the old services are draining. It must
        # stop the real trial before the challenge and leave all original services healthy.
        try:
            a.rehearse()
            raise AssertionError("Pending update was accepted")
        except r.Hold as exc:
            assert "pending-updates" in str(exc)
        reports=[r.read(p) for p in tmp.glob("*-window-evidence.json")]
        assert sorted(d["stage"] for d in reports)==["pending-updates","validate-owner"]
        assert all(d["exit_code"]==1 and d["oom_killed"] is False for d in reports)
        assert not a.journal.exists() and not a.trial.exists() and not a.approval.exists()
        assert all(r.healthy(cid,k,True) for k,cid in a.ids.items())
        assert not r.docker("ps","-aq","--filter","label=tsu.session")
        assert dbfile.read_bytes()==original
    finally:
        for cid in a.ids.values():
            r.docker("rm","-f",cid)


if __name__=="__main__":
    assert os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted"
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as d:
        exercise(Path(d))
    print("Synthetic Docker trial, unacknowledged update, recovery and online diagnostics passed.")
