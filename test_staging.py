"""No real Docker changes, network calls or production paths in controller tests."""
import io
import os
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

import stage_runtime
import staging
from store import init


class StageSafety(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(staging, "STATE", self.root))
        self.enterContext(patch.object(staging, "CONFIG", self.root/"private.json"))
        self.first = dict(tier=200, sha="1"*40, slot="a"*12, app="test:previous", image_id="first")
        self.second = dict(tier=200, sha="2"*40, slot="b"*12, app="test:next", image_id="second")
        self.state = dict(project="tsu-lite-"+"a"*12, settings={"STAGE_PORT": 18091},
                          active=self.first, proofs=[], api="api:test", api_id="telegram")

    def test_capacity_preserves_ram_disk_and_cpu(self):
        self.assertEqual(staging.ram_cap(200), 2688)
        for tier, threshold in [(200, 4736), (500, 5440), (1000, 6464), (2000, 8640)]:
            options = staging.budget(tier)
            self.assertGreaterEqual(options["STAGE_QUOTA_MIB"], tier)
            self.assertGreaterEqual(options["STAGE_PLAYBACK_MIB"], options["STAGE_QUOTA_MIB"]+48)
            staging.capacity(tier, threshold, 12288, 0.5)
            for values in [(threshold-1, 28000, 0.5), (11000, 12287, 0.5), (11000, 28000, 1.25)]:
                with self.assertRaises(ValueError):
                    staging.capacity(tier, *values)

    def test_disabled_resource_controller_refuses_start(self):
        with patch("platform.machine",return_value="aarch64"), patch("os.cpu_count",return_value=2), \
                patch("os.geteuid",return_value=1000), patch("shutil.which",return_value=True), \
                patch("staging.docker",side_effect=["2.40.3",'{"Architecture":"aarch64","MemoryLimit":false}']), \
                self.assertRaisesRegex(ValueError,"resource control"):
            staging.host_check(200)

    def test_volume_collision_does_not_reuse_existing_database(self):
        with patch("staging.docker",return_value=staging.data_name(self.state,self.first)) as docker:
            with self.assertRaises(ValueError):
                staging.volume(self.state,self.first,new=True)
            self.assertEqual(docker.call_count,1)
        with patch("staging.docker",return_value="foreign-owner"), self.assertRaises(ValueError):
            staging.volume(self.state,self.first)
        with self.assertRaises(ValueError):
            staging.data_name(dict(self.state,project="production"),self.first)

    def test_checked_release_and_ambient_compose_variables(self):
        with patch.object(staging, "ROOT", self.root), self.assertRaises(ValueError):
            staging.checkout("../main")
        with patch("staging.checkout",return_value=self.root), patch("staging.docker") as docker, \
                patch.dict(os.environ,COMPOSE_FILE="/foreign",STAGE_PORT="8091",LIVE_PAYMENTS_ENABLED="true"):
            staging.stop(self.state,self.first)
            args = docker.call_args
            self.assertIn("stop",args.args)
            self.assertNotIn("down",args.args)
            self.assertIn(self.state["project"],args.args)
            env = args.kwargs["env"]
            self.assertEqual(env["STAGE_PORT"],"18091")
            self.assertNotIn("LIVE_PAYMENTS_ENABLED",env)
            self.assertNotIn("COMPOSE_FILE",env)

    def test_new_limits_need_live_proofs(self):
        with patch("staging.stop") as stop, patch("staging.compose", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                staging.probe(self.state,"licensed","video",1,100000000)
            with self.assertRaises(ValueError):
                staging.switch(self.state,"resize","500")
            self.assertEqual(self.state["proofs"],[])
            stop.assert_not_called()
        with patch("staging.compose"), patch("staging.stop"), patch("staging.backup"), \
                patch("staging.host_check"), patch("staging.start"):
            for mb in (100,200):
                staging.probe(self.state,"licensed","video",mb,mb*1000000)
            with self.assertRaises(ValueError):
                staging.switch(self.state,"resize","2000")
            staging.switch(self.state,"resize","500")
            self.assertEqual(self.state["active"]["tier"],500)
            self.assertEqual(self.state["active"]["slot"],self.first["slot"])

    def test_unexpected_new_sha_stops_before_switch(self):
        with patch("staging.run",return_value="3"*40+" refs/heads/owner-auto-route-intake"), \
                patch("staging.stop") as stop, self.assertRaises(ValueError):
            staging.switch(self.state,"update",self.second["sha"])
        stop.assert_not_called()

    def test_failed_upgrade_does_not_select_candidate(self):
        with patch("staging.run",return_value=self.second["sha"]+" ref"), \
                patch("staging.host_check"), patch("staging.volume"), \
                patch("staging.create_release",return_value=self.second), patch("staging.stop"), \
                patch("staging.backup",return_value="backup"), patch("staging.restore") as restore, \
                patch("staging.start",side_effect=ValueError), self.assertRaises(ValueError):
            staging.switch(self.state,"update",self.second["sha"])
        restore.assert_called_once_with(self.state,self.second,"backup")
        self.assertEqual(self.state["active"],self.first)
        self.assertNotEqual(self.first["slot"],self.second["slot"])

    def test_rollback_preserves_current_snapshot_and_uses_previous_volume(self):
        self.state.update(active=self.second,previous=self.first)
        with patch("staging.checkout"),patch("staging.volume"),patch("staging.stop"), \
                patch("staging.image_id",return_value="first"), patch("staging.backup") as backup, \
                patch("staging.start") as start, patch("staging.restore") as restore:
            staging.switch(self.state,"rollback",None)
        self.assertEqual(backup.call_args.args[1],self.second)
        self.assertEqual(start.call_args.args[1],self.first)
        self.assertEqual(self.state["active"],self.first)
        self.assertEqual(self.state["previous"],self.second)
        restore.assert_not_called()

    def test_health_failure_before_poller_stops_stage(self):
        def compose(state,release,*args):
            if "exec" in args:
                raise ValueError("wrong identity")
        with patch("staging.host_check"), patch("staging.volume"), \
                patch("staging.image_id",side_effect=["telegram","first"]), \
                patch("staging.compose",side_effect=compose) as call, patch("staging.stop") as stop, \
                self.assertRaises(ValueError):
            staging.start(self.state,self.first)
        stop.assert_called_once()
        self.assertFalse(any("bot" in entry.args for entry in call.call_args_list))

    def test_identity_webhook_or_public_channel_fails_closed(self):
        me = {"id":123, "username":"testbot", "is_bot":True}
        with patch.dict(os.environ,TELEGRAM_BOT_TOKEN="123:fixture"):
            for replies in [[dict(me,username="wrong")],[me,{"url":"https://example.invalid"}],
                            [me,{"url":""},{"id":-1001,"type":"channel","username":"public"}]]:
                with self.assertRaises(ValueError):
                    stage_runtime.check_bot(Mock(side_effect=replies),"testbot","-1001")
            api=Mock(side_effect=[me,{"url":""},{"id":-1001,"type":"channel"},me,
                                  {"status":"administrator","can_post_messages":True}])
            stage_runtime.check_bot(api,"testbot","-1001")
            self.assertEqual([call.args[0] for call in api.call_args_list],
                             ["getMe","getWebhookInfo","getChat","getMe","getChatMember"])

    def test_online_database_backup_new_slot_and_checksum(self):
        old,new = self.root/"old",self.root/"new"
        old.mkdir()
        new.mkdir()
        with closing(sqlite3.connect(old/"store.db")) as db:
            init(db)
            db.execute("INSERT INTO owner_settings VALUES('example','before')")
            db.commit()
            stream = io.BytesIO()
            stage_runtime.transfer("snapshot",old,stream)
            db.execute("UPDATE owner_settings SET value='after' WHERE key='example'")
            db.commit()
            stream.seek(0)
            stage_runtime.transfer("restore",new,stream)
            with self.assertRaises(ValueError):
                stage_runtime.transfer("restore",new,stream)
        with closing(sqlite3.connect(new/"store.db")) as db:
            self.assertEqual(db.execute("SELECT value FROM owner_settings WHERE key='example'").fetchone()[0],"before")
        with patch("staging.database") as helper:
            path=new/"store.db"
            path.with_suffix(".sha256").write_text("0"*64+"  store.db\n")
            with self.assertRaises(ValueError):
                staging.restore(self.state,self.second,path)
            helper.assert_not_called()

    def test_secret_file_permissions(self):
        staging.save(self.state)
        self.assertEqual(staging.CONFIG.stat().st_mode & 0o777,0o600)

    def test_runtime_limits_require_real_cgroup_caps(self):
        service = [{"ID":"fixture","Service":"catalogue"}]
        with patch("staging.docker",return_value="0 0 0 false"), self.assertRaises(ValueError):
            staging.verify_limits(service,200)
        with patch("staging.docker",return_value="738197504 250000000 96 false"):
            staging.verify_limits(service,200)

    def test_termux_bootstrap_uses_reviewed_sha_and_refuses_repeat(self):
        # Stub every remote command, including the SSH transport. No real connections.
        stubs = r"""
        function ssh() { bash -c "${!#}"; }
        function uname() { echo aarch64; }
        function id() { echo 1000; }
        function docker() { echo docker-compose; }
        function git() {
          case "$1" in
            ls-remote|-C) echo "$FAKE_HEAD" ;;
            clone) mkdir "${!#}" ;;
            *) return 1 ;;
          esac
        }
        function python3() { echo "stub-$*"; }
        export -f ssh uname id docker git python3
        """
        script = Path(__file__).with_name("termux_stage.sh").read_text().replace("</dev/tty","")
        def remote(head):
            return subprocess.run(["bash","-c",stubs+script],env={"HOME":str(self.root),"FAKE_HEAD":head},
                                  text=True,input="ubuntu@test\n"+"1"*40+"\nSTAGE\n",capture_output=True)
        self.assertNotEqual(remote("2"*40).returncode,0)
        self.assertFalse((self.root/"tsu-lite-stage").exists())
        good = remote("1"*40)
        self.assertEqual(good.returncode,0,good.stderr)
        self.assertIn("stub-control.py start",good.stdout)
        self.assertNotEqual(remote("1"*40).returncode,0)
        self.assertTrue((self.root/"tsu-lite-stage"/"control.py").is_symlink())

    def test_daily_rotation_preserves_unrelated_backups_and_defers_on_pressure(self):
        import worker
        from types import SimpleNamespace
        folder = self.root/"backups"
        folder.mkdir()
        for name in ("2000-01-01.db","2000-01-02.db","2000-01-03.db","separate.db"):
            (folder/name).write_bytes(b"untouched")
        with patch.object(worker,"ROOT",self.root), patch.object(worker,"DB",self.root/"stage.db"), \
                patch.dict(os.environ,{"DAILY_BACKUPS":"3","DATA_MIN_FREE_MB":"8192"},clear=True):
            with patch("shutil.disk_usage",return_value=SimpleNamespace(free=2048)), self.assertLogs(level="WARNING"):
                worker.tick()
            self.assertEqual(len(list(folder.glob("*.db"))),4)
            with patch("shutil.disk_usage",return_value=SimpleNamespace(free=20000*staging.MIB)):
                worker.tick()
            self.assertFalse((folder/"2000-01-01.db").exists())
            self.assertEqual((folder/"separate.db").read_bytes(),b"untouched")
            self.assertEqual(len(list(folder.glob("*.db"))),4)

    def test_data_and_cache_reserves_are_independent(self):
        from types import SimpleNamespace
        import media_monitor
        cache = self.root/"cache"
        env={"MEDIA_CACHE_DIR":str(cache),"MEDIA_MIN_FREE_MB":"48","DATA_MIN_FREE_MB":"8192"}
        def usage(path):
            size=320 if cache in Path(path).parents else 12000
            free=300 if size==320 else 8100
            return SimpleNamespace(total=size*staging.MIB,free=free*staging.MIB,used=(size-free)*staging.MIB)
        with patch.dict(os.environ,env,clear=True), patch("shutil.disk_usage",side_effect=usage):
            self.assertEqual(media_monitor.report(self.root)["media_alert"],"data")
