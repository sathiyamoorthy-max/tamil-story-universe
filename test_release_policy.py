import base64
import hashlib
import json
import os
from contextlib import closing
from pathlib import Path
import time
import unittest
from unittest.mock import patch,Mock

import campaigns
import staging
import store
import upstream_watch as watch
from test_dealers import signed


class Policy(unittest.TestCase):
    def setUp(self):
        self.db=self.enterContext(closing(store.connect(":memory:")))
        store.init(self.db)
        self.repo="my-saver-bot"
        self.now=int(time.time())
        self.key="k"*40
        self.env=self.enterContext(patch.dict(os.environ,OWNER_TELEGRAM_ID="10",TSU_TESTED_SHA="b"*40))
        self.head="c"*40
        self.files=dict(watch.BASE[self.repo]["files"])
        self.files["README.md"]="a"*40
        self.policy=dict(repo=self.repo,sha=self.head,previous=watch.BASE[self.repo]["sha"],
            build=watch.BASE[self.repo]["build"],action="reference-only",adapter_sha="b"*40,
            owner_approved=True,ci_passed=True,staging_passed=True,security_reviewed=True,expires=self.now+3600)

    def read(self,repo,path):
        if path=="commits/main":
            return dict(sha=self.head,commit={"tree":{"sha":"f"*40}})
        if path.startswith("git/blobs"):
            return dict(encoding="base64",content=base64.b64encode(self.code).decode())
        return dict(truncated=False,tree=[dict(type="blob",mode="100644",path=p,sha=h) for p,h in self.files.items()])

    def test_signed_reference_only_policy_and_rollback(self):
        watch.observe(self.db,self.repo,self.read)
        for bad in [dict(ci_passed=False),dict(staging_passed=False),dict(expires=self.now),
                    dict(previous="0"*40),dict(adapter_sha="a"*40),dict(owner_approved=False)]:
            with self.assertRaises(ValueError):
                watch.accept(self.db,self.repo,signed({**self.policy,**bad},self.key),self.key,self.now)
        certificate=signed(self.policy,self.key)
        watch.accept(self.db,self.repo,certificate,self.key,self.now)
        with self.assertRaises(ValueError):watch.accept(self.db,self.repo,certificate,self.key,self.now)
        with self.assertRaises(ValueError):watch.control(self.db,11,self.repo,"rollback")
        watch.control(self.db,10,self.repo,"rollback")
        row=self.db.execute("SELECT * FROM reference_heads WHERE repo=?",(self.repo,)).fetchone()
        self.assertEqual(row["accepted"],watch.BASE[self.repo]["sha"])
        self.assertEqual(row["observed"],self.head)

    def test_breaking_candidate_build_and_integrity(self):
        self.code=b"fixture only, never execute"
        self.files.update({"requirements.txt":"3"*40,"auth.py":"2"*40,"migration.sql":"4"*40,"main.py":"8"*40})
        with self.assertRaises(ValueError):watch.observe(self.db,self.repo,self.read)
        self.files["main.py"]=hashlib.sha1(b"blob "+str(len(self.code)).encode()+b"\0"+self.code).hexdigest()
        watch.observe(self.db,self.repo,self.read)
        row=watch.report(self.db,10)["candidates"][0]
        self.assertEqual(row["state"],"held")
        self.assertEqual(row["build"],hashlib.sha256(self.code).hexdigest())
        self.assertTrue({"migration","dependencies","permissions","code-or-unknown"}<=set(json.loads(row["flags"])))
        with self.assertRaises(ValueError):watch.accept(self.db,self.repo,signed(dict(self.policy,build=row["build"]),self.key),self.key,self.now)

    def test_local_probe_isolated_and_failed_probe_blocks_reference(self):
        self.assertTrue(watch.local_contract())
        with patch.object(watch,"local_contract",return_value=False):
            watch.observe(self.db,self.repo,self.read)
        data=watch.report(self.db,10)
        self.assertEqual(data["checks"][0]["outcome"],"failed")
        self.assertEqual(data["candidates"][0]["state"],"held")
        with self.assertRaises(ValueError):watch.accept(self.db,self.repo,signed(self.policy,self.key),self.key,self.now)

    def test_periodic_hold_and_bounded_backoff(self):
        with patch.object(watch,"observe",side_effect=TimeoutError) as call:
            with patch.dict(os.environ,UPSTREAM_WATCH_ENABLED="false"):watch.tick(self.db)
            call.assert_not_called()
            with patch.dict(os.environ,UPSTREAM_WATCH_ENABLED="true"):
                for _ in range(5):
                    with self.db:self.db.execute("UPDATE reference_heads SET due=0 WHERE repo=?",(self.repo,))
                    watch.tick(self.db)
        row=self.db.execute("SELECT failures,due FROM reference_heads WHERE repo=?",(self.repo,)).fetchone()
        self.assertGreater(row["due"],self.now)
        self.assertEqual(row["failures"],4)

    def test_fixed_read_only_api_and_no_private_token_for_public(self):
        with patch.dict(os.environ,UPSTREAM_PRIVATE_READ_TOKEN="synthetic-read-only"):
            with patch("gateway.request") as request:
                request.return_value.__enter__.return_value.read.return_value=b"{}"
                watch.fetch(self.repo,"commits/main")
                req=request.call_args.args[0]
                self.assertEqual(req.get_method(),"GET")
                self.assertNotIn("Authorization",req.headers)
                watch.fetch("Save-recricted-pro","commits/main")
                self.assertIn("Authorization",request.call_args.args[0].headers)
                with self.assertRaises(ValueError):watch.fetch("unknown","commits/main")

    def test_expired_marketing_credentials_no_dispatch(self):
        sid=self.db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        with self.db:
            self.db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
            self.db.execute("INSERT INTO episodes VALUES(?,1,'audio','test')",(sid,))
        key=campaigns.schedule(self.db,10,sid,"x",self.now,"test rights")
        env=dict(CAMPAIGNS_ENABLED="true",CAMPAIGN_TESTED="x",CAMPAIGN_EXPIRIES_JSON=json.dumps({"x":self.now}))
        send=Mock()
        campaigns.tick(self.db,env,send,self.now)
        send.assert_not_called()
        self.assertEqual(self.db.execute("SELECT state FROM campaigns WHERE id=?",(key,)).fetchone()[0],"held")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM dealer_notices").fetchone()[0],1)

    def test_release_guard(self):
        code=Path(__file__).with_name(".github")/"workflows"/"ci.yml"
        if code.exists():
            for guard in ("TSU_PRODUCTION_ENABLED","TSU_STAGED_SHA == github.sha","TSU_APPROVED_SHA == github.sha"):
                self.assertIn(guard,code.read_text())
        self.assertEqual(staging.PROOFS[2000],{100,200,500,1000})
        self.assertEqual(staging.ram_cap(1000),4416)

    def test_auto_recovery_only_before_external_work(self):
        old={"sha":"1"*40}
        new={"sha":"2"*40}
        for started in (True,False):
            state={"active":old}
            def start(state,release,before_poll=None):
                if release==new:
                    if started:before_poll()
                    raise ValueError("health")
            with patch("staging.run",return_value=new["sha"]+" ref"), patch("staging.host_check"), \
                    patch("staging.volume"),patch("staging.create_release",return_value=new),patch("staging.stop"), \
                    patch("staging.backup"),patch("staging.restore"),patch("staging.start",side_effect=start) as run:
                with self.assertRaises(ValueError):staging.switch(state,"update",new["sha"])
            self.assertEqual(run.call_count,1 if started else 2)
            self.assertEqual(state["active"],old)
            if not started:self.assertEqual(run.call_args.args[1],old)
