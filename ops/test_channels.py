"""Release-specific tests. Synthetic Telegram inputs never enter an acceptance receipt."""
import asyncio
from contextlib import closing,redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
import test_channel_release
import store
import channel_sync
from ops import release as r, history_recount as recount, history_report as report
from ops.test_native import ENV


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        a=self.a=r.Release(self.root,self.root,profile="bot-only")
        a.ids={k:str(i)*64 for i,k in enumerate(r.ACTORS,1)}
        a.previous=r.BASE
        a.image="test"
        self.session="ab"*8

    def record(self,version):
        a=self.a
        fingerprint=r.BASE_CONTROL if version==r.BASE else hashlib.sha256(Path(r.__file__).read_bytes()+r.WINDOW.encode()).hexdigest()
        spec=dict(root=str(a.root),target=version,profile="bot-only",controller=fingerprint,
                  operating=r.operating_settings(ENV,ENV["TELEGRAM_VAULT_CHAT_ID"]),image=a.image)
        j=dict(mode="production",phase="active",session=self.session,pending=a.ids,release=spec)
        r.write(a.active,dict(root=str(a.root),sha=version,ids=a.ids,session=self.session))
        r.write(a.state/(self.session+"-active.json"),j)
        return j

    def test_existing_357_mapping_grant_and_storage_survive_initialization(self):
        old=self.root/"old"
        old.mkdir()
        release=r.Release(Path.cwd(),self.root)
        for name,blob in release.manifest(r.BASE).items():
            if name.endswith(".py") or name=="catalogue.json":
                (old/name).write_bytes(r.run("git","cat-file","blob",blob,raw=True))
        subprocess.run([sys.executable,"-B","-c","import store;db=store.connect('base.db');store.init(db);db.close()"],
                       cwd=old,check=True)
        with closing(store.connect(old/"base.db")) as db,patch.dict(os.environ,ENV,clear=True):
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='channel_links'").fetchone())
            with db:
                db.execute("INSERT INTO stories VALUES('demo','AVATAR','human','monthly',0,1,NULL,NULL,NULL)")
                db.execute("INSERT INTO series_rights VALUES('demo','fixture-rights')")
                db.execute("INSERT INTO grants VALUES(12,'demo',2100000000,'fixture-pass',0)")
                db.execute("INSERT INTO managed_publisher_sources VALUES('-100123','source',?,1)",
                           (json.dumps({"old title":"demo"}),))
                db.execute("INSERT INTO managed_vault_routes VALUES('demo','-100777','existing')")
            def before():
                return {t:[tuple(row) for row in db.execute("SELECT * FROM "+t)]
                   for t in ("stories","series_rights","grants","managed_vault_routes","managed_publisher_sources")}
            expected=before()
            store.init(db)
            store.init(db)
            def answer(method,**kw):
                if method=="getMe":return {"id":123456}
                if method=="getChat":return {"type":"channel","title":"changed channel","id":int(kw["chat_id"])}
                if method=="getChatMember":return {"status":"administrator","can_post_messages":True}
                self.fail("Unexpected external operation")
            owner=int(ENV["OWNER_TELEGRAM_ID"])
            batch=channel_sync.submit(db,owner,"-100123",False)
            self.assertTrue(channel_sync.connect_next(db,answer,batch))
            self.assertEqual(channel_sync.source(db,"-100123")["sid"],"demo")
            self.assertEqual(channel_sync.destination(db,"-100123","demo"),"-100777")
            self.assertEqual(before(),expected)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())

    def test_managed_active_requires_archived_original(self):
        a=self.a
        j=self.record(r.BASE)
        self.assertEqual(a.active_record(*reversed(a.discover())),j)
        for field,value in (("phase","trial"),("session","e"*16),("pending",{})):
            r.write(a.state/(self.session+"-active.json"),dict(j,**{field:value}))
            with self.assertRaises(r.Hold):a.active_record(r.BASE,a.ids)
        j["release"]["controller"]="9"*64
        r.write(a.state/(self.session+"-active.json"),j)
        with self.assertRaises(r.Hold):a.active_record(r.BASE,a.ids)

    def test_managed_runtime_binds_image_role_and_policy(self):
        j=self.record(r.TARGET)
        cfg=dict(User="10001",Entrypoint=["python"],Cmd=["-c",r.WINDOW,"poll"],
                 Labels={"tsu.role":"bot","tsu.session":self.session})
        item=dict(Id=self.a.ids["bot"],Image=self.a.image,Config=cfg,HostConfig={"ReadonlyRootfs":True})
        e=dict(ENV)
        self.a.check_managed(item,"bot",j,e)
        self.assertEqual(e["TSU_TESTED_SHA"],r.TARGET)
        self.assertTrue(all(e[k]=="false" for k in r.OFF))
        for field,value in (("Cmd",["-c","other","poll"]),("User","0"),("Labels",{})):
            with self.assertRaises(r.Hold):
                self.a.check_managed(dict(item,Config=dict(cfg,**{field:value})),"bot",j,dict(ENV))
        j["release"]["operating"]["APP_SECRET"]="unsafe"
        with self.assertRaises(r.Hold):self.a.check_managed(item,"bot",j,dict(ENV))

    def test_history_needs_exact_active_release_and_choice(self):
        self.record(r.BASE)
        with patch.object(r.sys.stdin,"isatty",return_value=True),patch.object(r.sys.stdout,"isatty",return_value=True),\
             patch.object(r.subprocess,"run") as cmd,patch("builtins.input",return_value="HISTORY"):
            with self.assertRaises(r.Hold):self.a.history_setup()
            cmd.assert_not_called()
            self.record(r.TARGET)
            self.a.history_setup()
            self.assertEqual(cmd.call_args.args[0][-3:],[r.TARGET,"HISTORY",self.a.ids["worker"]])
            r.write(self.a.journal,{})
            with self.assertRaises(r.Hold):self.a.history_setup()
            cmd.assert_called_once()

    def test_idle_wal_read_only_and_concurrent_change(self):
        parent=self.root/"data"
        parent.mkdir()
        dbfile=parent/"store.db"
        with closing(sqlite3.connect(dbfile)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE demo(t)")
        self.assertEqual(list(parent.iterdir()),[dbfile])
        original=dbfile.read_bytes()
        dbfile.chmod(0o444)
        parent.chmod(0o555)
        self.addCleanup(parent.chmod,0o700)
        def backup(path,inject=""):
            code=r.ONLINE_BACKUP.replace('"/data/store.db"',repr(str(dbfile))).replace(
                '"/tmp/online.db"',repr(str(path))).replace("assert os.statvfs(db.parent).f_flag & os.ST_RDONLY",
                "assert not db.parent.stat().st_mode & 0o222")
            if inject:
                code=code.replace("    assert idle() and before==stamp()",inject+"\\n    assert idle() and before==stamp()",1)
            return subprocess.run([sys.executable,"-I","-S","-c",code],capture_output=True)
        out=backup(self.root/"test.db")
        self.assertEqual(out.returncode,0,out.stderr)
        self.assertEqual(out.stdout,(self.root/"test.db").read_bytes())
        self.assertEqual(dbfile.read_bytes(),original)
        self.assertEqual(list(parent.iterdir()),[dbfile])
        for i,change in enumerate(("    before=()","    tmp.write_bytes(b'changed')","    idle=lambda:False")):
            refused=backup(self.root/str(i),change)
            self.assertNotEqual(refused.returncode,0)
            self.assertFalse(refused.stdout)

    def test_online_snapshot_limits_and_cleanup(self):
        data=self.root/"test.db"
        with closing(store.connect(data)) as db:store.init(db)
        def fake(*args,out,timeout):
            self.assertIn("--read-only",args)
            self.assertIn("--network=none",args)
            self.assertIn(self.a.ids["catalogue"]+":ro",args)
            self.assertIn("mode=ro",args[-1])
            self.assertNotIn("immutable=1",args[-1])
            out.write(data.read_bytes())
        with patch.object(r,"docker",side_effect=fake):
            with self.assertRaises(KeyboardInterrupt):
                with self.a.online_snapshot() as (path,digest):
                    self.assertEqual(r.verify_backup(data),digest)
                    raise KeyboardInterrupt
            self.assertFalse(path.exists())
            with closing(store.connect(data)) as db,db:
                db.execute("INSERT INTO channel_jobs(state) VALUES('uncertain')")
            with self.assertRaises(r.Hold):
                with self.a.online_snapshot():self.fail("Uncertain send passed")
            self.assertFalse(list(self.root.glob(".online-*")))

    def test_recovery_reinstates_managed_pointer(self):
        a=self.a
        j=self.record(r.TARGET)
        j.update(phase="reconcile",later_snapshot="new.db")
        j["release"].update(prior_session="c"*16,previous=r.BASE,ids=a.ids)
        r.write(a.journal,j)
        r.write(self.root/"new.json",{"sha256":"test"})
        a.resume_old=Mock()
        a.confirm=Mock()
        with patch.object(r,"verify_backup",return_value="test"):
            a.recover()
        a.confirm.assert_called_once_with("RECONCILED "+self.session)
        self.assertEqual(r.read(a.active)["session"],"c"*16)
        self.assertEqual(r.read(a.active)["sha"],r.BASE)
        a.resume_old.assert_called_once()

    def test_failed_recount_restarts_only_reader(self):
        with patch.object(recount.subprocess,"run") as cmd,self.assertRaises(TimeoutError):
            with recount.paused():raise TimeoutError()
        self.assertEqual([c.args[0] for c in cmd.call_args_list],
                         [["systemctl","--user",k,"tsu-history.service"] for k in ("stop","start")])


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.case=test_channel_release.ChannelRelease()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.path=Path(os.environ["STORY_DB"])

    def worker(self,op,**args):
        with closing(store.connect(self.path)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            return report.check(db,10,dict(op=op,chat=self.case.chat,**args))

    def summary(self):
        with closing(store.connect(self.path)) as db:
            return report.audit(db,10,self.case.chat)

    def test_long_history_reverse_recount_drift_and_privacy(self):
        case=self.case
        case.connect()
        items=[case.post(n*2,n) for n in range(1,3401) if n not in (4,20,340)]
        items.extend([case.post(6801,5),case.post(6802,1,"video"),case.post(6803,"2-3")])
        for i in range(0,len(items),100):
            case.page(items[i:i+100],done=i+100>=len(items),ceiling=6803)
            if not i:
                self.assertEqual(self.summary()["complete"],0)
                with self.assertRaises(ValueError):self.worker("signature")
        data=self.summary()
        self.assertEqual(data["complete"],1)
        self.assertNotIn(case.chat,json.dumps(data))
        self.assertNotIn("AVATAR",json.dumps(data))
        self.assertEqual([data["audio"][k] for k in ("detected","indexed","duplicates","missing","held","latest")],
                         [3399,3397,1,3,1,3400])
        self.assertEqual(data["video"]["detected"],1)
        class Telegram:
            async def get_messages(self,peer,limit):return [SimpleNamespace(id=6803)]
            async def iter_messages(self,peer,**kw):
                assert not kw["reverse"] and kw["max_id"]==6804
                for item in reversed(items):
                    yield SimpleNamespace(id=item["message_id"],item=item)
        def compare(protected=False):
            with redirect_stdout(io.StringIO()):
                peer=SimpleNamespace(broadcast=True,noforwards=protected)
                return asyncio.run(recount.compare(Telegram(),peer,lambda m:m.item,self.worker))
        self.assertEqual(compare(),(3400,3400))
        with self.assertRaises(PermissionError):compare(True)
        items[0]=case.post(2,44)
        with self.assertRaises(ValueError):compare()
        with closing(store.connect(self.path)) as db,self.assertRaises(ValueError):
            report.audit(db,12,case.chat)
        self.assertFalse(any(m in ("getFile","forwardMessage") for m,_ in case.calls))

    def test_report_traces_both_adapters_and_customer_delivery(self):
        case=self.case
        case.connect()
        case.page([case.post(2,1),case.post(4,2)])
        for mid,adapter in ((2,"file-copy"),(4,"save-pro")):
            with case.db:
                case.db.execute("""INSERT INTO channel_jobs(chat,sid,number,mid,kind,state,archive_mid,adapter)
                            VALUES(?,?,?,?,'audio','stored',?,?)""",(case.chat,case.sid,mid//2,mid,100+mid,adapter))
                case.db.execute("INSERT INTO channel_origins VALUES(?, 'audio',?,?,?,?)",
                    (case.sid,mid//2,case.chat,mid,channel_sync.source(case.db,case.chat)["reference"]))
        with case.db:
            case.db.execute("INSERT INTO native_requests VALUES('test',12,?,'audio',1,'sent',?,1)",(case.sid,int(r.time.time())))
        data=self.summary()["audio"]
        self.assertEqual([data[k] for k in ("file-copy","save-pro","customer_sends_48h")],[1,1,1])
        with case.db:case.db.execute("UPDATE channel_jobs SET state='uncertain' WHERE adapter='file-copy'")
        data=self.summary()["audio"]
        self.assertEqual([data[k] for k in ("file-copy","unresolved_sends")],[0,1])
