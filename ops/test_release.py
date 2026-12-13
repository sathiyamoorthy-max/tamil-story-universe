"""Only exercise the new release controls. All IDs, API responses and databases here are fixtures."""
from contextlib import closing, redirect_stdout
import io
from pathlib import Path
import hashlib
import hmac
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch, Mock
from urllib.error import HTTPError
from urllib.parse import urlencode
from ops import release as r, window as w

TOKEN="123456:fixture" + "a"*32
OWNER=111111
CONFIG=dict(TELEGRAM_BOT_TOKEN=TOKEN,OWNER_TELEGRAM_ID=str(OWNER),APP_SECRET="z"*42,
            STORY_DB="/data/store.db",MEDIA_ROOT="/data/media",MINIAPP_URL="https://story.invalid")
UPDATE={"update_id":19,"message":{"from":{"id":OWNER},"chat":{"type":"private","id":OWNER},
                                  "text":"/start tsu_test"}}


class ControlTests(unittest.TestCase):
    def test_bot_identity_pending_and_webhook(self):
        me=dict(username="TamilStoryUniversebot",is_bot=True,id=123456)
        hook=dict(url="",pending_update_count=0)
        with patch.dict(os.environ,CONFIG,clear=True):
            w.identity(Mock(side_effect=[me,hook]),True)
            for m,h in [(dict(me,id=1),hook),(dict(me,username="other"),hook),
                        (me,dict(hook,url="https://example.org")),(me,dict(hook,pending_update_count=1))]:
                with self.assertRaises(RuntimeError):
                    w.identity(Mock(side_effect=[m,h]),True)

    def test_payments_cannot_be_on(self):
        r.check_env(CONFIG)
        for key in r.OFF:
            with self.assertRaises(r.Hold):
                r.check_env(dict(CONFIG,**{key:"true"}))
        for key in ("OWNER_TELEGRAM_ID","TELEGRAM_BOT_TOKEN","APP_SECRET","MINIAPP_URL"):
            with self.assertRaises(r.Hold):
                r.check_env(dict(CONFIG,**{key:""}))

    def test_competing_identity(self):
        with patch.object(r,"docker",side_effect=["old unknown","123456"]):
            with self.assertRaises(r.Hold):
                r.quiet_pollers("123456",{"old"})

    def test_legacy_timer_refuses_handoff(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(r.Path,"home",return_value=Path(tmp)), \
                patch.dict(r.HOST,XDG_RUNTIME_DIR=tmp):
            r.legacy_guard()
            (Path(tmp)/"bus").touch()
            with patch.object(r,"run",return_value="tamil-story-update.timer"):
                with self.assertRaises(r.Hold):r.legacy_guard()

    def test_409_stops_retry(self):
        suspend=Mock()
        for code in (409,502):
            fail=Mock(side_effect=HTTPError("url",code,"error",None,None))
            with self.assertRaises(HTTPError):
                w.guard_conflicts(fail,suspend)("https://example.invalid/getUpdates",2)
        suspend.assert_called_once()

    def test_offset_after_owner_and_never_after_customer(self):
        def handle(update,db):
            self.assertEqual(len(call.mock_calls),1)
        call=Mock(side_effect=[[UPDATE],[{"update_id":20}]])
        w.owner_command(call,handle,None,OWNER,"tsu_test",time.monotonic()+5)
        self.assertEqual(call.call_args_list[1].kwargs,dict(offset=20,limit=1,timeout=0))
        for u in (dict(UPDATE,message={}),dict(UPDATE,message=dict(UPDATE["message"],text="hi")),
                  dict(UPDATE,message=dict(UPDATE["message"],successful_payment={})),
                  dict(UPDATE,message=dict(UPDATE["message"],document={"file_id":"1"})),
                  dict(UPDATE,message=dict(UPDATE["message"],**{"from":{"id":2}})),
                  {"update_id":1,"channel_post":{}},{"update_id":1,"pre_checkout_query":{}}):
            call=Mock(return_value=[u])
            with self.assertRaises(RuntimeError):
                w.owner_command(call,handle,None,OWNER,"tsu_test",time.monotonic()+5)
            call.assert_called_once_with("getUpdates",limit=1,timeout=5)

    def test_no_ack_after_failure(self):
        call=Mock(return_value=[UPDATE])
        with self.assertRaises(OSError):
            w.owner_command(call,Mock(side_effect=OSError),None,OWNER,"tsu_test",time.monotonic()+5)
        self.assertEqual(call.call_count,1)
        with self.assertRaises(TimeoutError):
            w.owner_command(call,Mock(),None,OWNER,"tsu_test",0)

    def test_no_disk_env_or_injection(self):
        with r.env_file(CONFIG) as (path,fds):
            data=subprocess.check_output(["cat",path],pass_fds=fds)
            self.assertIn(TOKEN.encode(),data)
        self.assertFalse(Path(path).exists())
        with self.assertRaises(r.Hold),r.env_file({"KEY":"\nLIVE_PAYMENTS_ENABLED=true"}):
            pass

    def test_snapshot_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"test.db"
            with closing(sqlite3.connect(f)) as db:
                db.execute("CREATE TABLE telegram_inbox(state TEXT)")
                with self.assertRaises(r.Hold):
                    r.verify_backup(f)
                for table in ("stories","grants","orders","episodes","telegram_audio","payment_review","deliveries"):
                    db.execute("CREATE TABLE "+table+"(state TEXT)")
                self.assertEqual(r.verify_backup(f),hashlib.sha256(f.read_bytes()).hexdigest())
                for table,stage in (("deliveries","uncertain"),("telegram_inbox","copying")):
                    with db:db.execute("INSERT INTO "+table+" VALUES(?)",(stage,))
                    with self.assertRaises(r.Hold):
                        r.verify_backup(f)
                    with db:db.execute("DELETE FROM "+table)

    def test_frozen_copy_with_and_without_wal(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"source.db"
            with closing(sqlite3.connect(f)) as db:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("CREATE TABLE data(x)")
                with db:db.execute("INSERT INTO data VALUES('committed')")
                self.assertTrue(Path(str(f)+"-wal").is_file())
                with self.assertRaises(RuntimeError):
                    w.copy_frozen(f,Path(tmp)/"no.db")
                with patch.object(w.os,"statvfs",return_value=Mock(f_flag=os.ST_RDONLY)):
                    w.copy_frozen(f,Path(tmp)/"with-wal.db")
            self.assertFalse(Path(str(f)+"-wal").exists())
            with patch.object(w.os,"statvfs",return_value=Mock(f_flag=os.ST_RDONLY)):
                w.copy_frozen(f,Path(tmp)/"closed.db")
            for name in ("with-wal.db","closed.db"):
                with closing(sqlite3.connect(Path(tmp)/name)) as backup:
                    self.assertEqual(backup.execute("SELECT x FROM data").fetchone(),("committed",))

    def test_exclusive_lease(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock=Path(tmp)/"lock"
            with r.locked(lock):
                with self.assertRaises(r.Hold):
                    r.locked(lock)
            with r.locked(lock):
                pass

    def test_manifest_completeness(self):
        actual=json.loads(r.run(sys.executable,"-I","-S","-c",r.MANIFEST.replace("'/app'","'.'")))
        release=r.Release(Path.cwd(),Path.cwd())
        r.check_manifest(release.manifest(release.git("rev-parse","HEAD")),actual)
        actual.pop("requirements.txt")
        with self.assertRaises(r.Hold):
            r.check_manifest(release.manifest(release.git("rev-parse","HEAD")),actual)

    def test_ci_exact_approval(self):
        ctl=Path(r.__file__).resolve().parents[1].name
        values=dict(GITHUB_ACTIONS="true",GITHUB_REF_PROTECTED="true",GITHUB_EVENT_NAME="push",
                    TSU_MAINTENANCE_ENABLED="true",GITHUB_REPOSITORY=r.REPO,GITHUB_SHA=ctl,TSU_CONTROLLER_SHA=ctl,
                    GITHUB_REF="refs/tags/tsu-promote-"+r.TARGET,TSU_PRODUCTION_ENABLED="true",
                    TSU_STAGED_SHA=r.TARGET,TSU_APPROVED_SHA=r.TARGET,TSU_VERIFIED_MAIN_SHA=r.TARGET)
        r.automation_gate(r.TARGET,values)
        for key in values:
            with self.assertRaises(r.Hold):
                r.automation_gate(r.TARGET,dict(values,**{key:"wrong"}))


class TransitionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.release=a=r.Release(root,root)
        a.ids={k:k for k in r.ACTORS}
        a.number="123456"
        a.git=Mock(return_value=r.TARGET+" refs/heads/main")
        a.spec=dict(target=r.TARGET,previous=r.PREVIOUS,image="demo",ids=a.ids,images=a.ids,root=str(root))
        self.receipt=dict(session="drill",release=a.spec,completed=int(time.time()),
                          events=["owner-reply","signed-login","library","owner-panel","restored"])
        self.approval=dict(session="drill",release=a.spec,time=int(time.time()),offsite=True,drained=True)

    def test_missing_wrong_expired_evidence(self):
        a=self.release
        now=self.receipt["completed"]
        r.check_evidence(self.receipt,self.approval,a.spec,now)
        for receipt,approval,n in [(self.receipt,dict(self.approval,session="other"),now),
                (self.receipt,dict(self.approval,release={}),now),(self.receipt,self.approval,now+3600),
                (dict(self.receipt,events=[]),self.approval,now),
                (dict(self.receipt,completed=now-86401),self.approval,now),
                (self.receipt,dict(self.approval,offsite=False),now)]:
            with self.assertRaises(r.Hold):
                r.check_evidence(receipt,approval,a.spec,n)

    def test_no_receipt_on_timeout_or_failed_restoration(self):
        a=self.release
        a.quiesce=Mock()
        a.observe=Mock(side_effect=TimeoutError)
        a.resume_old=Mock()
        r.write(a.trial,self.receipt)
        r.write(a.approval,self.approval)
        with self.assertRaises(TimeoutError):a.rehearse()
        a.resume_old.assert_called_once()
        self.assertFalse(a.approval.exists() or a.trial.exists())
        a.observe=Mock(return_value=self.receipt["events"][:-1])
        a.resume_old=Mock(side_effect=r.Hold("bad health"))
        with self.assertRaises(r.Hold):a.rehearse()
        self.assertFalse(a.trial.exists())

    def test_order_and_rehearsal(self):
        a=self.release
        trace=[]
        a.stop=lambda ids: trace.append("stop")
        a.assert_fenced=lambda j: trace.append("fence")
        a.snapshot=lambda j: trace.append("copy")
        def observe(j):
            trace.append("exclusive trial")
            return self.receipt["events"][:-1]
        a.observe=observe
        a.resume_old=lambda j: trace.append("original healthy")
        with patch.object(r.time,"sleep"),redirect_stdout(io.StringIO()):a.rehearse()
        self.assertEqual(trace,["stop","fence","copy","fence","exclusive trial","original healthy"])
        self.assertIn("restored",r.read(a.trial)["events"])
        self.assertFalse(a.approval.exists())

    def test_error_before_exposure_rolls_back_once(self):
        a=self.release
        r.write(a.trial,self.receipt)
        r.write(a.approval,self.approval)
        a.quiesce=Mock(side_effect=r.Hold("disk full"))
        a.resume_old=Mock()
        a.halt=Mock()
        with self.assertRaises(r.Hold):a.promote()
        a.resume_old.assert_called_once()
        a.halt.assert_not_called()
        self.assertFalse(a.approval.exists())
        with self.assertRaises(r.Hold):a.promote()
        a.quiesce.assert_called_once()

    def test_changed_main_restores_before_exposure(self):
        a=self.release
        r.write(a.trial,self.receipt)
        r.write(a.approval,self.approval)
        a.quiesce=Mock()
        a.git=Mock(return_value=r.PREVIOUS+" refs/heads/main")
        a.assert_fenced=Mock()
        a.create=Mock()
        a.resume_old=Mock()
        with patch.object(r,"docker") as request:
            with self.assertRaises(r.Hold):a.promote()
        a.resume_old.assert_called_once()
        request.assert_not_called()

    def test_error_after_exposure_quarantines(self):
        a=self.release
        r.write(a.trial,self.receipt)
        r.write(a.approval,self.approval)
        a.quiesce=Mock()
        a.assert_fenced=Mock()
        a.create=lambda j,k: j["pending"].update({k:k+"-new"})
        a.resume_old=Mock()
        a.stop=Mock()
        a.snapshot=Mock(return_value="newest.db")
        def inspect(cid):
            return dict(Image="demo",Config={"Labels":{"tsu.session":r.read(a.journal)["session"],
                                                        "tsu.role":cid.removesuffix("-new")}})
        with patch.object(r,"docker"),patch.object(r,"inspect",side_effect=inspect), \
                patch.object(r,"wait_for",side_effect=r.Hold("health failed")):
            with self.assertRaises(r.Hold):a.promote()
        a.stop.assert_called_once()
        a.resume_old.assert_not_called()
        self.assertEqual(r.read(a.journal)["phase"],"reconcile")
        self.assertFalse(a.active.exists())

    def test_original_must_stop_before_new_start(self):
        j=self.release.begin("trial")
        with patch.object(r,"inspect",return_value=dict(State={"Status":"running"})):
            with self.assertRaises(r.Hold):self.release.assert_fenced(j)


class MiniAppTests(unittest.TestCase):
    def test_owner_only_candidate_routes_and_actual_menu_handler(self):
        # A temporary synthetic test fixture cannot create production evidence.
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,dict(CONFIG,STORY_DB=tmp+"/test.db",
                                                               MEDIA_ROOT=tmp+"/media"),clear=True):
            from app import app
            import bot
            from store import connect
            now=int(time.time())
            observed=[]
            w.restrict(app,OWNER,now,observed.append)
            client=app.test_client()
            def login(uid,at=now):
                fields={"auth_date":str(at),"user":json.dumps({"id":uid})}
                secret=hmac.digest(b"WebAppData",TOKEN.encode(),"sha256")
                signed="\n".join(k+"="+v for k,v in sorted(fields.items()))
                fields["hash"]=hmac.digest(secret,signed.encode(),"sha256").hex()
                return client.post("/login",json={"initData":urlencode(fields)}).status_code
            self.assertEqual(client.get("/api/owner/integrations").status_code,401)
            self.assertEqual(login(OWNER+1),403)
            self.assertEqual(login(OWNER,now-60),403)
            self.assertEqual(client.post("/login",json={"initData":"invalid"}).status_code,403)
            self.assertEqual(login(OWNER),200)
            for route in ("stories","library","notifications","owner/payments","owner/series","owner/integrations"):
                self.assertEqual(client.get("/api/"+route).status_code,200,route)
            self.assertEqual(observed,["signed-login","library","owner-panel"])
            self.assertEqual(client.post("/api/notifications",json={"enabled":True}).status_code,403)
            self.assertEqual(client.post("/api/owner/integrations",json={}).status_code,403)
            self.assertEqual(client.get("/api/owner/audit").status_code,403)
            def reply(method,**data):
                return {"chat":{"id":data["chat_id"]},"message_id":123,"text":data["text"]}
            with closing(connect(os.environ["STORY_DB"])) as db,patch.object(bot,"call",side_effect=reply):
                w.owner_reply(bot,OWNER,UPDATE,db)
            with patch.object(bot,"handle",return_value=None),self.assertRaises(RuntimeError):
                w.owner_reply(bot,OWNER,UPDATE,None)
