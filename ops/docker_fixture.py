"""Hosted Linux CI only. Test handoff primitives on throwaway data, no Telegram requests."""
from pathlib import Path
from unittest.mock import patch
import os
import json
import secrets
import sqlite3
import tempfile
from ops import release as r

assert os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
image="python:3.12-slim"
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    root.chmod(0o755)
    f=root/"store.db"
    db=sqlite3.connect(f)
    db.execute("PRAGMA journal_mode=WAL")
    for table in ("stories","grants","orders","episodes","telegram_audio","payment_review","telegram_inbox"):
        db.execute("CREATE TABLE "+table+"(state TEXT)")
    db.execute("INSERT INTO stories VALUES('committed in WAL')")
    db.commit()
    for path in root.glob("store.db*"):path.chmod(0o644)
    original=f.read_bytes()
    fixture_env={"TELEGRAM_BOT_TOKEN":"123456:fixture-token","OPAQUE":"x = $ word","STORY_DB":"/data/store.db"}
    with r.env_file(fixture_env) as (file,fds):
        cid=r.docker("create","--pull=never","--network=bridge","--env-file",file,
                     "--volume",tmp+":/data",image,"python","-c","pass",pass_fds=fds)
    pending={}
    try:
        assert r.docker("inspect","--format",r.BOT_IDS,cid)=="123456"
        a=r.Release(root,root,profile="bot-only")
        a.old={"catalogue":r.inspect(cid)}
        a.env={"catalogue":fixture_env}
        a.image=a.old["catalogue"]["Image"]
        a.ids={"catalogue":cid}
        a.volume=tmp
        j=dict(session=secrets.token_hex(8),pending=pending,phase="stopped",
               release=dict(image=a.image,ids=a.ids,previous=r.PREVIOUS))
        saved=root/a.snapshot(j)
        with sqlite3.connect(saved) as backup:
            assert backup.execute("SELECT state FROM stories").fetchone()==("committed in WAL",)
        offline="""import os
assert os.statvfs('/data').f_flag & os.ST_RDONLY
assert os.environ['LIVE_PAYMENTS_ENABLED']=='false'
assert os.environ['TSU_RELEASE_MODE']=='bot-only'
assert not os.environ['MINIAPP_URL'] and not os.environ['WEBSITE_HOST']
assert os.environ['OPAQUE']=='x = $ word'
assert os.environ['STORY_DB']=='/tmp/window.db'
open('/tmp/test','xb').close()
print('offline ok')
"""
        with patch.object(r,"WINDOW",offline):
            win=a.create(j,"window")
        assert r.docker("start","-a",win)=="offline ok"
        live=a.create(j,"catalogue")
        assert r.inspect(live)["HostConfig"]["RestartPolicy"]["Name"]=="no"
        assert f.read_bytes()==original
    finally:
        db.close()
        for obj in [*pending.values(),cid]:
            r.docker("rm",obj)
print("Fixture passed. No live bot, credentials or staging data used.")

# Real Docker layer test on this disposable x86 runner. No ARM64 claim or production tag.
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    release=r.Release(Path.cwd(),root,profile="bot-only")
    ctx=root/"base"
    ctx.mkdir()
    for name,blob in release.manifest(r.BASE).items():
        (ctx/name).write_bytes(r.run("git","cat-file","blob",blob,raw=True))
    (ctx/"Dockerfile").write_text("FROM python:3.12-slim\nWORKDIR /app\nCOPY . /app/\n")
    base="tsu-candidate:"+r.BASE[:7]
    r.docker("build","--network=none","--pull=false","--quiet","-t",base,str(ctx))
    content=release.overlay()
    ident=r.docker("build","--quiet","--pull=false","--network=none","-",body=content).splitlines()[-1]
    candidate=json.loads(r.docker("image","inspect",ident))[0]
    layers=json.loads(r.docker("image","inspect",base))[0]["RootFS"]["Layers"]
    print("Base layer count",len(layers),"new layer count",len(candidate["RootFS"]["Layers"]))
    assert layers and candidate["RootFS"]["Layers"][:-1]==layers
    runtime=json.loads(r.docker("run","--rm","--pull=never","--read-only","--network=none",
                               "--cap-drop=ALL","--user=10001","--entrypoint=python",
                               ident,"-I","-S","-c",r.MANIFEST))
    r.check_manifest(release.manifest(r.TARGET),runtime)
print("Python-only overlay matches the complete pinned application manifest.")
