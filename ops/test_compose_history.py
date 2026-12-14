"""A Compose history reader is independent of release evidence. No network or real login."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

from ops import compose_history as c, release as r, compose_probe, history_report
from ops.test_native import ENV
import test_channel_release
import store


class ComposeTests(unittest.TestCase):
    def setUp(self):
        self.temp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(Path,"home",return_value=self.temp))
        self.enterContext(patch.object(c,"STATE",self.temp/"unmanaged"))
        self.enterContext(patch.object(c,"ROOT",self.temp/".local/state/tsu-history"))
        c.ROOT.mkdir(mode=0o700,parents=True)
        self.enterContext(patch.object(c,"BINDING",c.ROOT/"compose-reader.json"))
        self.enterContext(c.warnings.catch_warnings())
        self.addCleanup(c.logging.disable,c.logging.root.manager.disable)
        self.enterContext(patch.object(r.sys,"argv",["test"]))
        self.env=dict(ENV)
        self.items={}
        self.root=self.temp/"app"
        self.root.mkdir()
        self.config=self.root/".env"
        self.config.write_text("fixture")
        self.config.chmod(0o600)
        (self.root/"compose.yaml").touch()
        self.manifest={str(i)+".py":str(i) for i in range(62)}
        for f in ("history_reader.py","history_bridge.py"):
            content=Path(f).read_bytes()
            self.manifest[f]=hashlib.sha1(b"blob "+str(len(content)).encode()+b"\0"+content).hexdigest()
        for i,kind in enumerate(r.ACTORS,1):
            cid=str(i)*64
            labels={"com.docker.compose.service":kind,"com.docker.compose.project.working_dir":str(self.root),
                    "com.docker.compose.project":"fixture","com.docker.compose.oneoff":"False"}
            self.items[cid]={"Id":cid,"Image":"sha256:"+cid,"State":{"Running":True,"Paused":False,
                            "Restarting":False,"OOMKilled":False,"Health":{"Status":"healthy"}},
                            "HostConfig":{"Privileged":False},
                            "Config":{"Cmd":c.COMMANDS[kind],"Labels":labels,"Env":[k+"="+v for k,v in self.env.items()],
                                      "WorkingDir":"/app","User":"appuser"},
                            "Mounts":[dict(Source="/fixture",Name="test",Destination="/data",Type="volume",RW=True)]}
        def git(*args):
            return {"remote":"https://github.com/"+r.REPO+".git","rev-parse":str(self.root) if
                    args[-1]=="--show-toplevel" else r.TARGET}[args[0]]
        self.enterContext(patch.object(r.Release,"git",side_effect=git))
        self.runtime=dict(self.manifest)
        self.enterContext(patch.object(r.Release,"manifest",return_value=self.manifest))
        self.enterContext(patch.object(r,"inspect",side_effect=self.items.__getitem__))
        self.docker=self.enterContext(patch.object(r,"docker",side_effect=self.fake))

    def fake(self,*args,**kw):
        if args[0]=="ps":return "\n".join(self.items)
        if args[0]=="compose":
            self.assertIn("config",args)
            return json.dumps({"services":{k:{"environment":self.env} for k in r.ACTORS}})
        if args[0]=="image":
            return json.dumps([dict(Id=args[2],Os="linux",Architecture={"x86_64":"amd64","aarch64":"arm64"}[os.uname().machine],Config={})])
        if args[0]=="exec" and args[-1]==r.MANIFEST:return json.dumps(self.runtime)
        self.fail("Unexpected Docker operation")

    def test_no_receipt_no_tested_sha_marker_needed(self):
        before=self.config.read_bytes()
        record=c.verify(self.root)
        self.assertEqual(record["target"],r.TARGET)
        self.assertEqual(record["ids"]["worker"],"2"*64)
        self.assertFalse(c.STATE.exists())
        self.assertNotIn(ENV["TELEGRAM_BOT_TOKEN"],json.dumps(record))
        self.assertNotIn(ENV["APP_SECRET"],json.dumps(record))
        self.assertEqual(self.config.read_bytes(),before)

    def test_drift_fails_closed(self):
        bot=self.items["1"*64]
        worker=self.items["2"*64]
        for obj,change in ((worker["Config"],dict(Cmd=["python","other.py"])),
                           (bot["State"]["Health"],dict(Status="unhealthy")),
                           (bot["Config"]["Labels"],{"com.docker.compose.project":"other"}),
                           (worker["Mounts"][0],dict(Source="/other")),
                           (worker["Config"]["Labels"],{"org.opencontainers.image.revision":"0"*40}),
                           (worker["Config"],dict(Env=worker["Config"]["Env"]+["LIVE_PAYMENTS_ENABLED=true"])),
                           (self.env,dict(OWNER_TELEGRAM_ID="3")),
                           (self.runtime,{"bot.py":"mismatch"})):
            with patch.dict(obj,change),self.assertRaises(r.Hold):c.verify(self.root)
        c.STATE.mkdir()
        (c.STATE/"transition.json").touch()
        with self.assertRaises(r.Hold):c.verify(self.root)

    def test_shared_monitor_excludes_deployment(self):
        with c.stable_release(),c.stable_release(),self.assertRaises(r.Hold):
            r.locked(self.temp/".tsu-update.lock")
        with r.locked(self.temp/".tsu-update.lock"),self.assertRaises(r.Hold):
            with c.stable_release():pass

    def test_compose_login_and_worker_are_bound_without_any_release_state(self):
        record=dict(c.verify(self.root),source="-100123")
        r.write(c.BINDING,record)
        reader=c.ROOT/("reader-"+r.TARGET+".py")
        reader.write_bytes(Path("history_reader.py").read_bytes())
        reader.chmod(0o600)
        r.write(c.ROOT/"application.json",[7,"a"*32])
        class Client:
            async def start(self,**kwargs):
                print("private-login-name")
            async def is_user_authorized(self):return True
            async def get_me(self):return SimpleNamespace(bot=False,id=int(ENV["OWNER_TELEGRAM_ID"]))
            async def disconnect(self):pass
        output=io.StringIO()
        with patch.dict(sys.modules,{"telethon":SimpleNamespace(TelegramClient=Mock(return_value=Client()))}),\
             patch.object(c,"execute",return_value={}) as execute,patch.object(sys.stdin,"isatty",return_value=True),\
             patch.object(sys.stderr,"isatty",return_value=True),contextlib.redirect_stdout(output):
            c.launch("--login")
            execute.assert_called_once_with(record,c.BRIDGE,{"actor":int(ENV["OWNER_TELEGRAM_ID"]),"op":"next"})
            self.assertNotIn("private-login-name",output.getvalue())
            self.assertNotIn("a"*32,output.getvalue())
        self.assertFalse(c.STATE.exists())
        self.runtime["history_bridge.py"]="changed"
        with self.assertRaises(r.Hold):c.launch("--run")

    def test_credential_free_probe_and_active_rights(self):
        case=test_channel_release.ChannelRelease()
        self.addCleanup(case.doCleanups)
        case.setUp()
        case.connect()
        case.page([case.post(1,1),case.post(4,3),case.post(8,3)])
        methods=[]
        def api(method,**params):
            methods.append(method)
            if method=="getMe":return dict(is_bot=True,id=123456,username="TamilStoryUniversebot")
            if method=="getWebhookInfo":return {"url":""}
            return case.call(method,**params)
        with patch.object(compose_probe.vault,"api",side_effect=api):
            row=compose_probe.probe(history_report,case.db,10,case.chat,True)
            self.assertEqual(row["audio"]["repeats"],["3"])
            self.assertEqual(row["audio"]["gaps"],["2"])
            self.assertEqual(set(methods),{"getMe","getWebhookInfo","getChat","getChatMember"})
            case.protected=True
            with self.assertRaises(ValueError):compose_probe.probe(history_report,case.db,10,case.chat,True)
            case.protected=False
            with contextlib.closing(store.connect(os.environ["STORY_DB"])) as db,db:
                db.execute("UPDATE stories SET licensed=0 WHERE id=?",(case.sid,))
            with self.assertRaises(ValueError):compose_probe.probe(history_report,case.db,10,case.chat,False)

    def test_setup_only_changes_reader_binding(self):
        row=dict(complete=1,review_required=0)
        with patch.object(c,"display"),patch.object(c,"report",return_value=row),\
             patch.object(c.subprocess,"run") as start, contextlib.redirect_stdout(io.StringIO()):
            c.setup(self.root,"-100123")
            self.assertEqual(start.call_args.args[0][-2:],["COMPOSE","2"*64])
        self.assertFalse(c.STATE.exists())
        self.assertEqual(c.BINDING.stat().st_mode&0o777,0o600)
        self.assertEqual(self.config.read_bytes(),b"fixture")
        with patch.object(c,"report",side_effect=r.Hold("unverified")),patch.object(c.subprocess,"run") as start,\
             contextlib.redirect_stdout(io.StringIO()),self.assertRaises(r.Hold):
            c.setup(self.root,"-100123")
        start.assert_not_called()
