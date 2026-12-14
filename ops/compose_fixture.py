"""Hosted CI only. Isolated throwaway Compose project with mock Telegram and real worker bridge."""
from pathlib import Path
import json
import os
import secrets
import subprocess
import tempfile
from unittest.mock import patch

from ops import release as r, compose_history as c
from ops.test_native import ENV

TRANSPORT=r'''
import io,json,time,urllib.request
original=urllib.request.OpenerDirector.open
def offline(self,req,*args,**kwargs):
    url=req if isinstance(req,str) else req.full_url
    if url.startswith("http://127.0.0.1:"):return original(self,req,*args,**kwargs)
    m=url.split("/")[-1]
    data=json.loads(req.data)
    if m=="getMe":result=dict(username="TamilStoryUniversebot",is_bot=True,id=123456)
    elif m=="getWebhookInfo":result={"url":"","pending_update_count":0}
    elif m=="getUpdates":time.sleep(1);result=[]
    elif m=="setMyCommands":result=True
    elif m=="getChat":result=dict(id=int(data["chat_id"]),title="Fixture",type="channel")
    elif m=="getChatMember":result=dict(user={"id":123456},status="administrator",can_post_messages=True)
    else:raise AssertionError("Unexpected API method")
    return io.BytesIO(json.dumps({"ok":True,"result":result}).encode())
urllib.request.OpenerDirector.open=offline
'''

# Only this synthetic database is populated; no release state or actual Telegram identity.
SEED=r'''
import os,store,channel_sync,telegram_vault
db=store.connect("/data/store.db")
uid=int(os.environ["OWNER_TELEGRAM_ID"])
batch=channel_sync.submit(db,uid,"-100123",False)
assert channel_sync.connect_next(db,telegram_vault.api,batch)
rows,key=channel_sync.pending(db,uid,batch)
assert len(rows)==1
channel_sync.authorize(db,uid,batch,key)
db.close()
'''


def exercise(root):
    assert os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted"
    project="tsu-history-test-"+secrets.token_hex(5)
    repo=root/"app"
    r.run("git","clone","--quiet","--no-checkout","--shared",".",str(repo))
    r.run("git","-C",str(repo),"checkout","--quiet","--detach",r.TARGET)
    r.run("git","-C",str(repo),"remote","set-url","origin","https://github.com/"+r.REPO+".git")
    env=repo/".env"
    env.write_text("".join(f"{k}={v}\n" for k,v in ENV.items()))
    env.chmod(0o600)
    before=env.read_bytes()
    (repo/"fixture").mkdir()
    (repo/"fixture/sitecustomize.py").write_text(TRANSPORT)
    (repo/"fixture/Dockerfile").write_text("""FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY --chmod=0644 *.py *.html *.js catalogue.json ./
COPY fixture/sitecustomize.py /usr/local/lib/python3.12/site-packages/
RUN mkdir /data && chown 10001 /data
USER 10001
CMD ["gunicorn","--bind","0.0.0.0:8091","--workers","2","--threads","4","--timeout","120","app:app"]
""")
    (repo/".dockerignore").write_text(".git\n.env\n")
    r.docker("build","--quiet","--pull=false","-t",project,"-f",str(repo/"fixture/Dockerfile"),str(repo),timeout=120)
    override=repo/"fixture/service.json"
    override.write_text(json.dumps({"networks":{"default":{"internal":True}},"services":{
        role:{"image":project,"healthcheck":{"interval":"2s"}} for role in r.ACTORS}}))
    def compose(*args):
        return r.docker("compose","--project-name",project,"--project-directory",str(repo),
                        "--env-file",str(env),"-f",str(repo/"compose.yaml"),"-f",str(override),
                        "--profile","telegram",*args,timeout=120)
    with patch.object(c,"STATE",root/"no-release-state"):
        try:
            compose("up","-d","--no-build","--pull","never","--wait","--wait-timeout","90","catalogue","worker","bot")
            rec=c.verify(repo)
            rec["source"]="-100123"
            starts={k:r.inspect(cid)["State"]["StartedAt"] for k,cid in rec["ids"].items()}
            worker=rec["ids"]["worker"]
            r.docker("exec",worker,"python","-B","-c",SEED)
            info=c.report(rec,True)
            assert not info["complete"] and info["scanned_messages"]==0
            actor=int(ENV["OWNER_TELEGRAM_ID"])
            def call(op,**payload):
                return c.execute(rec,c.BRIDGE,dict(actor=actor,op=op,**payload))
            job=call("next")
            assert job["cursor"]==0 and job["chat"]=="-100123"
            page=[dict(message_id=n,caption="Episode "+str(ep),document=dict(file_size=1245,mime_type="audio/mpeg"))
                  for n,ep in [(1,1),(5,3),(8,3)]]
            call("page",**dict(job,ids=[1,5],ceiling=8,posts=page[:2],done=False))
            assert c.report(rec)["cursor"]==5
            r.wait_for(lambda: bool(call("next")),"next page",10)
            job=call("next")
            assert job["cursor"]==5
            call("page",**dict(job,ids=[8],posts=page[2:],done=True))
            final=c.report(rec)
            assert final["complete"] and final["scanned_messages"]==3
            audio=final["audio"]
            assert audio["gaps"]==["2"] and audio["repeats"]==["3"]
            assert audio["duplicates"]==audio["missing"]==1 and audio["indexed"]==2 and audio["imported"]==0
            assert starts=={k:r.inspect(cid)["State"]["StartedAt"] for k,cid in rec["ids"].items()}
            assert not c.STATE.exists() and before==env.read_bytes()
        finally:
            compose("down","-v")
    print("PASS disposable Compose identity, private vault, resumed scan, gaps, duplicates, no restart or release state")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:exercise(Path(tmp))
