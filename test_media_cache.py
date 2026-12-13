import fcntl
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from flask import Flask
import gateway
import media_cache
import media_monitor
import store


def key(data):
    return hashlib.sha256(data).hexdigest()


class PlaybackCache(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = dict(MEDIA_CACHE_DIR=str(self.base/"scratch"), LOCAL_BOT_MEDIA_ROOT=str(self.base/"source"),
                        TELEGRAM_ONLY_STORAGE="true", MEDIA_MIN_FREE_MB="1", MEDIA_CACHE_MAX_MB="1",
                        MEDIA_CACHE_MAX_FILES="2")
        self.enterContext(patch.dict(os.environ, self.env, clear=True))
        self.cache = media_cache.configured()
        self.source = self.base/"source"/"music"/"original.mp3"
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(b"original")
        self.cache.clean()

    def keep(self, data):
        return self.cache.acquire(key(data), lambda: data)

    def expire(self):
        for marker in self.cache.root.glob("*.used"):
            os.utime(marker, (1, 1))
        self.cache.clean()

    def test_lru_count_and_byte_pressure(self):
        for data in (b"one", b"two"):
            self.keep(data).close()
        os.utime(self.cache.root/(key(b"two")+".used"), (100, 100))
        self.keep(b"three").close()
        self.assertFalse((self.cache.root/(key(b"two")+".media")).exists())
        self.assertEqual(self.cache.usage(), (8, 2))
        self.keep(b"x"*gateway.MIB).close()
        self.assertEqual(self.cache.usage(), (gateway.MIB, 1))
        with self.assertRaises(OSError):
            self.keep(b"x"*(gateway.MIB+1))
        self.assertEqual(self.cache.usage(), (gateway.MIB, 1))

    def test_ttl_cleaner_never_touches_originals_links_or_other_files(self):
        root = self.cache.root
        link, hard = root/("a"*64+".media"), root/("b"*64+".part")
        link.symlink_to(self.source)
        os.link(self.source, hard)
        foreign = root/"other.tmp"
        foreign.write_text("keep")
        orphan = root/("c"*64+".part")
        orphan.write_bytes(b"crashed")
        partial = root/("d"*64+".part")
        with partial.open("wb") as out:
            fcntl.flock(out, fcntl.LOCK_EX)
            with self.cache.acquire(key(b"original"), lambda: self.source) as stream:
                self.expire()
                self.assertEqual(stream.read(), b"original")
                self.assertTrue(partial.exists())
        self.expire()
        self.assertEqual(self.cache.usage(), (0, 0))
        self.assertFalse(orphan.exists() or partial.exists())
        self.assertTrue(link.is_symlink() and hard.exists() and foreign.exists())
        self.assertEqual(self.source.read_bytes(), b"original")
        with self.assertRaises(ValueError):
            gateway.local_file({"file_path": str(self.source)})

    def test_process_death_releases_lease_and_recovers_incomplete_fill(self):
        code = """import media_cache, os, sys, fcntl
cache = media_cache.configured()
stream = cache.acquire(sys.argv[1],lambda: b'lease')
out = (cache.root/('a'*64+'.part')).open('wb')
fcntl.flock(out, fcntl.LOCK_EX)
print('ready',flush=True)
input()
os._exit(0)
"""
        with subprocess.Popen([sys.executable, "-c", code, key(b"lease")], stdout=subprocess.PIPE,
                              stdin=subprocess.PIPE, text=True) as process:
            try:
                self.assertEqual(process.stdout.readline().strip(), "ready")
                self.expire()
                self.assertEqual(self.cache.usage(), (5, 2))
            finally:
                process.communicate("\n", timeout=10)
        self.expire()
        self.assertEqual(self.cache.usage(), (0, 0))

    def test_no_duplicate_download_and_no_eviction_under_pressure(self):
        self.cache.count = 1
        started, release = Event(), Event()
        def get():
            started.set()
            self.assertTrue(release.wait(timeout=5))
            return b"movie"
        fetch = Mock(side_effect=get)
        with ThreadPoolExecutor(8) as pool:
            pending = [pool.submit(self.cache.acquire, key(b"movie"), fetch) for _ in range(8)]
            self.assertTrue(started.wait(timeout=5))
            release.set()
            streams = [self.enterContext(job.result(timeout=5)) for job in pending]
        fetch.assert_called_once_with()
        for stream in streams[:-1]:
            stream.close()
        with self.assertRaises(OSError):
            self.keep(b"new")
        self.assertEqual(streams[-1].read(), b"movie")
        streams[-1].close()
        self.keep(b"new").close()
        self.assertEqual(self.cache.usage(), (3, 1))

    def test_low_space_and_failed_fills_leave_no_temporary_files(self):
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=gateway.MIB)):
            with self.assertRaises(OSError):
                self.keep(b"no")
        for failure in ("posix_fallocate", "fsync", "replace"):
            with patch("os."+failure, side_effect=OSError("disk")):
                with self.assertRaises(OSError):
                    self.keep(b"fail")
            self.assertFalse(list(self.cache.root.glob("*.part")))
        with self.assertRaises(ValueError):
            self.cache.acquire(key(b"expected"), lambda: b"bad")
        self.assertEqual(self.cache.usage(), (0, 0))

    def test_corrupt_entry_repaired_from_identical_original_only(self):
        self.keep(b"audio").close()
        path = next(self.cache.root.glob("*.media"))
        path.write_bytes(b"other")
        fetch = Mock(return_value=b"audio")
        with self.cache.acquire(key(b"audio"), fetch) as stream:
            self.assertEqual(stream.read(), b"audio")
        fetch.assert_called_once()
        with self.assertRaises(ValueError):
            self.cache.acquire("../outside", fetch)

    def test_head_cancelled_range_and_416_release_file(self):
        app = Flask(__name__)
        @app.get("/")
        def serve():
            return gateway.response(self.keep(b"x"*65536), "video/mp4", "episode.mp4")
        with app.test_client() as client:
            with client.get("/", headers={"Range":"bytes=42-45000"}, buffered=False) as response:
                self.assertEqual(response.status_code, 206)
                self.expire()
                self.assertEqual(self.cache.usage(), (65536, 1))
            self.expire()
            self.assertEqual(self.cache.usage(), (0, 0))
            with client.head("/") as response:
                self.assertEqual(response.content_length, 65536)
            with client.get("/", headers={"Range":"bytes=9999999-"}) as response:
                self.assertEqual(response.status_code, 416)
            self.expire()
            self.assertEqual(self.cache.usage(), (0, 0))

    def test_storage_policy_and_source_size_checks(self):
        for unsafe in ("", "/", "relative", str(self.base), str(self.source.parent/"cache")):
            with patch.dict(os.environ, MEDIA_CACHE_DIR=unsafe), self.assertRaises(ValueError):
                media_cache.configured()
        import import_episode, private_backup, remote_backup
        for function, args in [(import_episode.ingest, (None, None, None, None)),
                               (private_backup.backup, (None, None, None, True)),
                               (remote_backup.backup_remote, ([], None, None))]:
            with self.assertRaises(ValueError):
                function(*args)
        self.assertEqual(gateway.limit(), 20*gateway.MIB)
        with patch.dict(os.environ, LOCAL_BOT_API_URL="http://telegram-bot-api:8081", LOCAL_BOT_MAX_MB="2000"):
            with self.source.open("wb") as f:
                f.truncate(2000*gateway.MIB + 1)
            with self.assertRaises(ValueError):
                gateway.local_file({"file_path": str(self.source)})
            self.source.write_bytes(b"a")
            for value in (True, 0, 3):
                with self.assertRaises(ValueError):
                    gateway.local_file({"file_path":str(self.source), "file_size":value})

    def test_alert_is_redacted_rate_limited_and_recovers(self):
        db = self.enterContext(closing(store.connect(self.base/"db")))
        store.init(db)
        api = Mock()
        self.keep(b"x"*gateway.MIB).close()
        with patch.dict(os.environ, OWNER_TELEGRAM_ID="77", MEDIA_DISK_ALERTS_ENABLED="true"), \
             patch("shutil.disk_usage", return_value=SimpleNamespace(free=10*gateway.MIB, total=11*gateway.MIB, used=gateway.MIB)), \
             self.assertLogs(level="WARNING"):
            for now in (1, 2, 3601):
                media_monitor.maintain(db, self.base, api, now=now)
            self.assertEqual(api.call_count, 2)
            self.assertIn("cache_quota", api.call_args.kwargs["text"])
            self.assertEqual(api.call_args.kwargs["chat_id"], 77)
            self.assertNotIn(str(self.base), str(api.call_args))
            self.expire()
            media_monitor.maintain(db, self.base, api, now=3602)
            self.assertTrue(api.call_args.kwargs["text"].endswith("ok"))
            self.assertEqual(api.call_count, 3)

    def test_idle_hit_revalidates_and_failed_admission_does_not_drop_live_item(self):
        self.keep(b"old").close()
        marker = next(self.cache.root.glob("*.used"))
        os.utime(marker, (1, 1))
        fetch = Mock(return_value=b"old")
        with self.cache.acquire(key(b"old"), fetch):
            fetch.assert_called_once()
            os.utime(marker, (1, 1))
            self.cache.acquire(key(b"old"), self.fail).close()
            self.assertEqual(self.cache.usage(), (3, 1))

    def test_disk_warning_without_alert_opt_in(self):
        db = self.enterContext(closing(store.connect(self.base/"db")))
        store.init(db)
        api = Mock()
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=0, total=100, used=100)), \
             self.assertLogs(level="WARNING"):
            media_monitor.maintain(db, self.base, api)
            self.assertIn("telegram", media_monitor.report(self.base)["media_alert"])
        api.assert_not_called()

    @unittest.skipUnless(Path("/dev/shm").is_dir(), "needs a second local filesystem")
    def test_database_only_snapshot_restore(self):
        from backup_restore import inspect, restore
        import private_backup, json
        dest = Path(self.enterContext(tempfile.TemporaryDirectory(dir="/dev/shm")))
        if dest.stat().st_dev == self.base.stat().st_dev:
            self.skipTest("second filesystem required")
        path = self.base/"db"
        with closing(store.connect(path)) as db, db:
            store.init(db)
            sid = db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
            db.execute("INSERT INTO episodes VALUES(?,1,?,?)", (sid,key(b"a"),"telegram:"+key(b"a")))
            db.execute("INSERT INTO telegram_audio VALUES(?,1,'a','ua','-1001',1)", (sid,))
            db.execute("INSERT INTO video_assets VALUES(?,1,?,'v','uv','-1001',2)", (sid,key(b"v")))
        previous = os.umask(0o077)
        try:
            snapshot = private_backup.backup(path, self.base/"media", dest)
            result = restore(snapshot, self.base/"restore-test")
        finally:
            os.umask(previous)
        self.assertEqual(result["telegram_references_only"], 1)
        self.assertEqual(result["video_references"], 1)
        self.assertFalse((dest/"remote-media").exists())
        with closing(store.connect(self.base/"restore-test"/"store.db")) as db:
            self.assertEqual(db.execute("SELECT file_id FROM video_assets").fetchone()[0], "v")
        manifest = snapshot/"manifest.json"
        manifest.write_text(json.dumps(dict(json.loads(manifest.read_text()),remote_video_references=4)))
        with self.assertRaises(ValueError):
            inspect(snapshot)

    def test_gate_contention_is_bounded_and_does_not_trigger_a_new_fetch(self):
        with self.cache.gate(key(b"busy")):
            with self.assertRaises(media_cache.FillInProgress):
                with self.cache.gate(key(b"busy"), timeout=0):
                    self.fail("a second worker started the same download")

    def test_staging_probe_refuses_unlicensed_and_payment_enabled(self):
        from stage_probe import check
        db = self.enterContext(closing(store.connect(self.base/"db")))
        store.init(db)
        sid = db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        with db:
            db.execute("INSERT INTO video_assets VALUES(?,1,?,'v','unique-v','-1001',2)", (sid,key(b"v")))
        with patch.dict(os.environ, TELEGRAM_VAULT_ENABLED="true", TELEGRAM_VAULT_CHAT_ID="-1001",
                        LOCAL_BOT_API_URL="http://telegram-bot-api:8081"), patch("telegram_vault.fetch_audio") as fetch:
            with self.assertRaises(ValueError):
                check(db, sid, "video", 1, 1)
            with db:
                db.execute("UPDATE stories SET licensed=1 WHERE id=?", (sid,))
            with patch.dict(os.environ, LIVE_PAYMENTS_ENABLED="true"), self.assertRaises(ValueError):
                check(db, sid, "video", 1, 1)
            fetch.assert_not_called()
