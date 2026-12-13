"""Controller regression cases. No network, secrets or production state."""
from contextlib import closing, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request

import gateway
from ops import release as r, window as w
from ops.test_native import ENV


class Protocol(unittest.TestCase):
    def test_host_never_replays_untrusted_strings(self):
        hidden="secret-password-PRIVATE"
        raw=("\n".join([hidden,"TSU challenge tsu_123456789abc","TSU stage "+hidden,
                        "TSU failure listener "+hidden+" other 7 0 0",
                        "TSU failure webhook HTTPError "+hidden+" 7 401 0",
                        "TSU failure get-me HTTPError window.py 18 401 0 "+hidden,
                        "TSU failure health OtherError window.py 1234567 0 0"]))
        self.assertEqual(r.protocol(raw),{})
        exc=HTTPError("https://example.invalid/"+hidden,409,hidden,None,None)
        name,src,line,status,errno=w.error_fields(exc)
        self.assertEqual((name,status,errno),("HTTPError",409,0))
        self.assertNotIn(hidden,str(r.failure_fields(exc)))
        self.assertTrue(r.protocol("TSU failure poll-owner HTTPError request.py 100 409 0")["conflict"])

    def test_inner_process_suppresses_third_party_errors(self):
        import subprocess
        import sys
        script="""
from ops import window as w
import sys
def fail():
    w.stage("poll-owner")
    print("private message")
    print("secret password", file=sys.stderr)
    raise w.HTTPError("https://example.invalid/botTOKEN",409,"PRIVATE",None,None)
w.trial=fail
w.main("trial")
"""
        result=subprocess.run([sys.executable,"-c",script],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,1)
        self.assertEqual(result.stderr,"")
        self.assertRegex(result.stdout,r"^TSU stage poll-owner\nTSU failure poll-owner HTTPError window.py \d+ 409 0\nTSU conflict\n$")

    def test_pending_fails_closed_with_callsite(self):
        me=dict(id=123456,is_bot=True,username=w.BOT)
        with patch.dict(os.environ,ENV,clear=True):
            for value in (1,False,None,"0",-1):
                try:
                    w.identity(Mock(side_effect=[me,dict(url="",pending_update_count=value)]),True)
                    self.fail("accepted invalid queue")
                except RuntimeError as exc:
                    kind,file,line,_,_=w.error_fields(exc)
                    self.assertEqual(w._stage,"pending-updates")
                    self.assertEqual((kind,file),("RuntimeError","window.py"))
                    self.assertIn("count == 0",r.WINDOW.splitlines()[line-1])

    def test_read_only_at_both_boundaries(self):
        original=Mock()
        bot=SimpleNamespace(TOKEN=ENV["TELEGRAM_BOT_TOKEN"],call=original)
        url=gateway.CLOUD+"/bot"+bot.TOKEN+"/"
        with patch.object(gateway,"request") as transport:
            w.restrict_diagnostic(bot)
            for method in ("getMe","getWebhookInfo"):
                bot.call(method)
                gateway.request(Request(url+method,data=b"{}"),timeout=1)
            for method in ("deleteWebhook","sendMessage","getUpdates","setMyCommands","sendAudio"):
                with self.assertRaises(RuntimeError):bot.call(method)
                with self.assertRaises(RuntimeError):gateway.request(Request(url+method,data=b"{}"),timeout=1)
            with self.assertRaises(RuntimeError):bot.call("getMe",offset=1)
            with self.assertRaises(RuntimeError):gateway.request(Request("https://example.invalid/getMe"),timeout=1)
            with self.assertRaises(RuntimeError):gateway.request(Request(url+"getMe",data=b'{"offset":2}'),timeout=1)
            def local_menu(update,db):
                if update["message"]["text"]=="/channels":
                    return bot.call("sendMessage",chat_id=1234,text="📡 சேனல்கள்")
                bot.call("sendMessage",chat_id=1234,text="Owner access verified")
                bot.call("sendMessage",chat_id=1234,text="OWNER CONTROL CENTRE")
            bot.handle=local_menu
            w.probe_poll(bot,Mock(),1234)
            with self.assertRaises(RuntimeError):bot.call("getUpdates")
            with self.assertRaises(RuntimeError):bot.call("sendMessage",chat_id=1234)
            self.assertEqual(transport.call_count,2)
            self.assertEqual(original.call_count,2)


class Diagnostic(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=root=Path(tmp.name)
        self.a=a=r.Release(root,root,profile="bot-only")
        a.ids={kind:kind for kind in r.ACTORS}
        a.previous=r.PREVIOUS
        a.number="123456"
        a.spec=dict(profile=a.profile,volume="private",root=str(root),image="fixture",ids=a.ids,
                    images=a.ids,previous=r.PREVIOUS,target=a.target,controller="a"*64)
        self.session="d"*16
        self.j=dict(session=self.session,pending={"window":"temp"},release=a.spec,number=a.number,
                    mode="trial",phase="trial",host_stage="host-monitor")
        self.path=root/(self.session+"-window-evidence.json")

    def backup(self):
        path=self.root/(self.session+"-ab123456.db")
        with closing(sqlite3.connect(path)) as db:
            for table in ("stories","episodes","grants","orders","payment_review","telegram_audio","telegram_inbox"):
                db.execute("CREATE TABLE "+table+"(state TEXT)")
        path.chmod(0o600)
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        r.write(path.with_suffix(".json"),dict(sha256=digest,phase="stopped",sha=r.PREVIOUS))
        r.write(self.root/(self.session+"-restored.json"),
                dict(self.j,snapshot=path.name,phase="restored",release=dict(self.a.spec,controller="b"*64)))
        return path,digest

    def test_verified_previous_snapshot_and_stream(self):
        path,digest=self.backup()
        self.assertEqual(self.a.last_snapshot(),(path,digest))
        data=path.read_bytes()
        w.read_snapshot(io.BytesIO(data),self.root/"ok.db",digest)
        with self.assertRaises(RuntimeError):w.read_snapshot(io.BytesIO(data+b"x"),self.root/"bad.db",digest)
        self.assertEqual(w._stage,"snapshot-digest")
        path.write_bytes(data+b"x")
        with self.assertRaises(r.Hold):self.a.last_snapshot()

    def test_snapshot_binding_and_file_safety(self):
        path,_=self.backup()
        with patch.dict(self.a.spec,image="other"),self.assertRaises(r.Hold):self.a.last_snapshot()
        path.chmod(0o644)
        with self.assertRaises(r.Hold):self.a.last_snapshot()
        other=path.rename(self.root/"real.db")
        other.chmod(0o600)
        path.symlink_to(other)
        with self.assertRaises(r.Hold):self.a.last_snapshot()

    def fixture_record(self,prior=False):
        self.a.spec["config"]="f"*64
        path,digest=self.backup()
        spec=dict(self.a.spec)
        events=r.OBSERVATIONS["bot-only"].copy()
        if prior:
            spec.update(controller=r.BASE_CONTROL,target=r.BASE,image="prior")
            events.discard("native-channels")
        completed=int(r.time.time())-(90000 if prior else 0)
        r.write(self.root/(self.session+"-restored.json"),
                dict(self.j,snapshot=path.name,phase="restored",observed_live=True,release=spec))
        r.write(self.path,dict(application=spec["target"],controller=spec["controller"],kind="window",
                               stage="complete",exit_code=0,oom_killed=False,at=completed))
        r.write(self.a.trial,dict(release=spec,session=self.session,events=sorted(events)+["restored"],completed=completed))
        self.a.confirm_cycles=Mock()
        return path,digest

    def test_historical_data_only_never_authorizes(self):
        obj=self.fixture_record(True)
        self.assertFalse(self.a.current_trial())
        self.assertEqual(self.a.last_snapshot(),obj)
        with self.assertRaises(r.Hold):self.a.approve()
        with patch.dict(self.a.spec,config="mismatch"),self.assertRaises(r.Hold):self.a.last_snapshot()
        r.write(self.path,dict(r.read(self.path),oom_killed=True))
        with self.assertRaises(r.Hold):self.a.last_snapshot()
        self.assertFalse(self.a.approval.exists())

    def test_current_receipt_requires_exact_trace(self):
        self.fixture_record()
        self.assertTrue(self.a.current_trial())
        original=r.read(self.path)
        for bad in (dict(exit_code=1),dict(oom_killed=True),dict(conflict=True),dict(refused=True),
                    dict(stage="challenge"),dict(application=r.BASE),dict(controller="other"),dict(kind="diagnostic")):
            r.write(self.path,dict(original,**bad))
            with self.assertRaises(r.Hold):self.a.current_trial()
        r.write(self.path,original)
        old=r.read(self.a.trial)
        r.write(self.a.trial,dict(old,events=[x for x in old["events"] if x!="native-integrations"]))
        with self.assertRaises(r.Hold):self.a.current_trial()
        r.write(self.a.trial,dict(old,completed=old["completed"]-86401))
        self.assertFalse(self.a.current_trial())
        with self.assertRaises(r.Hold):self.a.approve()
        self.assertFalse(self.a.approval.exists())

    def test_setup_is_idempotent_and_does_not_write_env(self):
        a=self.a
        a.env={k:{} for k in r.ACTORS}
        with patch.object(r.sys.stdin,"isatty",return_value=True),patch("builtins.input",return_value="-1001234") as ask,\
             patch.object(r,"docker",return_value="verified") as channel:
            saved=a.storage_policy(True)
            self.assertEqual(saved,a.storage_policy(True))
            ask.assert_called_once()
            self.assertNotIn("-1001234",repr(channel.call_args.args))
            self.assertEqual(channel.call_args.kwargs["body"],b'["-1001234"]')
        self.assertEqual(a.env["bot"],{})
        self.assertFalse((a.root/".env").exists())
        self.assertEqual(saved["TELEGRAM_ONLY_STORAGE"],"true")
        self.assertEqual(saved["MEDIA_CACHE_MAX_MB"],"256")
        self.assertEqual(saved["STUDIO_ENABLED"],"false")
        limited=r.operating_settings(dict(MEDIA_CACHE_MAX_MB="64",MEDIA_MIN_FREE_MB="3072"),"")
        self.assertEqual((limited["MEDIA_CACHE_MAX_MB"],limited["MEDIA_MIN_FREE_MB"]),("64","3072"))
        for bad in ("/data/media","/data/../secret","/data","/"):
            with self.assertRaises(r.Hold):r.operating_settings({"MEDIA_CACHE_DIR":bad},"")
        a.number="123457"
        with self.assertRaises(r.Hold):a.storage_policy()

    def test_private_vault_is_required_before_approval_and_cannot_be_a_dealer(self):
        a=self.a
        a.env={k:{} for k in r.ACTORS}
        with patch.object(r.sys.stdin,"isatty",return_value=True),patch("builtins.input",return_value="-10012"),\
             patch.object(r,"docker",return_value="denied"),self.assertRaises(r.Hold):
            a.storage_policy(True)
        self.assertFalse((self.root/"vault.json").exists())
        path,_=self.fixture_record()
        with self.assertRaises(r.Hold):a.approve()
        a.spec["operating"]=r.operating_settings({},"-10012")
        a.require_storage(path)
        with closing(sqlite3.connect(path)) as db,db:
            db.execute("CREATE TABLE dealer_sources(chat TEXT)")
            db.execute("INSERT INTO dealer_sources VALUES('-10012')")
        with self.assertRaises(r.Hold):a.require_storage(path,offline=True)

    def test_next_never_auto_approves_or_repeats_fresh_trial(self):
        old_mask=os.umask(0o077)
        self.addCleanup(os.umask,old_mask)
        for fresh in (True,False):
            service=Mock(target=r.TARGET,profile="bot-only")
            service.spec=self.a.spec
            service.validate.return_value=service.spec
            service.current_trial.return_value=fresh
            with patch.object(r,"Release",return_value=service),patch.object(r.Path,"home",return_value=self.root),\
                 patch.object(r.sys,"argv",["release.py","next",str(self.root),"--profile","bot-only"]):
                r.main()
            service.validate.assert_any_call(prepare=True,setup=True)
            service.approve.assert_not_called()
            service.promote.assert_not_called()
            self.assertEqual(service.rehearse.call_count,int(not fresh))
            self.assertEqual(service.diagnose.call_count,int(not fresh))
            if not fresh:
                service.confirm.assert_called_once_with("WINDOW "+r.TARGET)
                service.validate.assert_called_with(before_drain=True)

    def test_approved_transition_checks_pending_and_restarts_before_active(self):
        a=self.a
        a.env={"worker":{}}
        a.token=ENV["TELEGRAM_BOT_TOKEN"]
        a.image=a.spec["image"]
        a.old={"bot":{"NetworkSettings":{"Networks":{"tsu":{}}}}}
        a.spec["operating"]=r.operating_settings(ENV,"-1002")
        path,_=self.fixture_record()
        a.git=Mock(return_value=r.TARGET+" refs/heads/main")
        a.stop=Mock()
        a.quiesce=lambda j:j.update(snapshot=path.name)
        a.assert_fenced=Mock()
        a.create=lambda j,k:j["pending"].update({k:k+"-new"})
        a.resume_old=Mock()
        r.write(a.approval,dict(session=self.session,release=a.spec,time=int(r.time.time()),offsite=True,drained=True))
        with patch.object(r,"docker") as request,patch.object(r,"healthy",return_value=True),patch.object(r.time,"sleep"):
            a.promote()
        a.stop.assert_called_once_with({"bot":"bot-new"})
        self.assertEqual(a.confirm_cycles.call_count,2)
        calls=[item.args for item in request.call_args_list]
        self.assertEqual(calls[0][-1],"identity-quiet")
        self.assertEqual([act[1] for act in calls if act[0]=="start"],["catalogue-new","worker-new","bot-new","bot-new"])
        self.assertEqual(r.read(a.active)["sha"],r.TARGET)
        self.assertFalse(a.approval.exists() or a.journal.exists())

    def test_operator_gates_before_downtime(self):
        old_mask=os.umask(0o077)
        self.addCleanup(os.umask,old_mask)
        for failure in ("diagnose","confirm","recheck",None):
            service=Mock(target=r.TARGET,profile="bot-only")
            service.spec=self.a.spec
            service.validate.return_value=self.a.spec
            if failure=="recheck":
                service.validate.side_effect=[self.a.spec,{}]
            elif failure:
                getattr(service,failure).side_effect=r.Hold("stopped")
            with patch.object(r.Path,"home",return_value=self.root),patch.object(r,"Release",return_value=service), \
                 patch.object(r.sys,"argv",["release.py","window",str(self.root),"--profile","bot-only"]), \
                 redirect_stdout(io.StringIO()):
                if failure:
                    with self.assertRaises(r.Hold):r.main()
                    service.rehearse.assert_not_called()
                else:
                    r.main()
                    service.rehearse.assert_called_once_with()
                    self.assertEqual([c[0] for c in service.mock_calls],
                                     ["validate","diagnose","confirm","validate","rehearse"])
                    service.validate.assert_called_with(before_drain=True)
                service.validate.assert_any_call(False,prepare=False)
                service.promote.assert_not_called()
                service.approve.assert_not_called()

    def test_missing_snapshot_cannot_begin(self):
        with patch.object(r,"docker") as docker,redirect_stdout(io.StringIO()),self.assertRaises(r.Hold):
            self.a.diagnose()
        docker.assert_not_called()
        report=r.read(next(self.root.glob("*-diagnostic-evidence.json")))
        self.assertEqual(report["stage"],"host-snapshot")
        self.assertIsNone(report["exit_code"])
        self.assertFalse(self.a.journal.exists() or self.a.trial.exists())

    def inspect(self,cid):
        return dict(Config={"Env":[],"Labels":{"tsu.session":self.session,"tsu.role":"window"}},
                    HostConfig={"RestartPolicy":{"Name":"no"}},Image=cid,
                    State=dict(Status="exited",Running=False,Restarting=False,ExitCode=1,OOMKilled=False))

    def restore(self,log,actions,**kwargs):
        def docker(*args,**kw):
            if args[0]=="rm":
                self.assertTrue(self.path.exists())
                self.assertEqual(r.read(self.path)["exit_code"],1)
            actions.append(args)
        with patch.object(r,"docker",side_effect=docker),patch.object(r,"inspect",side_effect=self.inspect), \
             patch.object(r,"transcript",return_value=log,**kwargs),patch.object(r.time,"sleep"), \
             patch.object(r,"quiet_pollers"),patch.object(r,"healthy",return_value=True), \
             patch.object(self.a,"confirm_cycles"):
            self.a.resume_old(self.j)

    def test_early_refusal_before_exit_and_durable_redaction_before_rm(self):
        log=("private text\nTSU challenge tsu_123456789abc\nTSU stage health\n"
             "TSU failure pending-updates RuntimeError window.py 111 0 0\nTSU refused\n")
        with patch.object(self.a,"create",return_value="temp"),patch.object(self.a,"assert_fenced"), \
             patch.object(r,"inspect",side_effect=self.inspect),patch.object(r,"docker"), \
             patch.object(r,"transcript",return_value=log),self.assertRaisesRegex(r.Hold,"pending-updates"):
            self.a.observe(self.j)
        actions=[]
        with redirect_stdout(io.StringIO()) as out:
            self.restore(log,actions)
        self.assertEqual(actions,[("start","catalogue"),("start","worker"),("start","bot"),("rm","temp")])
        evidence=r.read(self.path)
        self.assertEqual((evidence["stage"],evidence["source"],evidence["line"]),("pending-updates","window.py",111))
        self.assertFalse(evidence["oom_killed"])
        self.assertEqual(self.path.stat().st_mode & 0o777,0o600)
        for secret in ("private text","tsu_123456789abc"):
            self.assertNotIn(secret,out.getvalue()+self.path.read_text())
        self.assertFalse(self.a.trial.exists() or self.a.journal.exists())

    def test_late_conflict_fences_until_reconciled(self):
        actions=[]
        with self.assertRaisesRegex(r.Hold,"409"):
            self.restore("TSU failure poll-owner HTTPError request.py 350 409 0\n",actions)
        self.assertEqual(actions,[])
        self.assertTrue(r.read(self.path)["conflict"])
        self.assertEqual(r.read(self.a.journal)["phase"],"conflict")
        with patch.object(self.a,"confirm",side_effect=r.Hold("manual")) as prompt,self.assertRaises(r.Hold):
            self.a.recover()
        prompt.assert_called_once_with("SINGLE POLLER "+self.session)

    def test_oom_has_no_invented_stack(self):
        state=self.inspect("temp")
        state["State"].update(ExitCode=137,OOMKilled=True)
        with patch.object(r,"inspect",return_value=state),patch.object(r,"transcript",return_value="TSU stage imports"):
            report=self.a.preserve(self.j,"window",r.Hold("private"))
        self.assertEqual((report["exit_code"],report["oom_killed"],report["stage"]),(137,True,"imports"))
        self.assertIsNone(report["exception"])
        self.assertNotIn("private",json.dumps(report))

    def test_missing_logs_or_failed_persistence_retains_container(self):
        for broken in ("logs","writer"):
            actions=[]
            def write(path,obj):
                if broken=="writer" and "evidence" in path.name:
                    raise OSError("private")
                real_write(path,obj)
            real_write=r.write
            with patch.object(r,"write",side_effect=write),self.assertRaisesRegex(r.Hold,"Retained"):
                self.restore("",actions,side_effect=r.Hold("private") if broken=="logs" else None)
            self.assertIn(("start","bot"),actions)
            self.assertNotIn(("rm","temp"),actions)
            self.assertFalse(self.a.trial.exists())

    def test_failed_fence_still_records_but_never_restarts(self):
        with patch.object(self.a,"stop",side_effect=r.Hold("failed")),self.assertRaises(r.Hold):
            actions=[]
            self.restore("TSU stage listener",actions)
        self.assertEqual(actions,[])
        self.assertEqual(r.read(self.path)["stage"],"listener")
