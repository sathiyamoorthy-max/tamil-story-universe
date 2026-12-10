import sqlite3,unittest,tempfile,hashlib,json
from pathlib import Path
from store import init
from remote_backup import remote_rows,backup_remote
from backup_restore import inspect,restore,digest
class RemoteBackupTests(unittest.TestCase):
    def test_audio_video_restore_and_corruption(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);snap=root/"snapshot";snap.mkdir()
            a,b=b"audio-fixture",b"video-fixture"
            sha=lambda data:hashlib.sha256(data).hexdigest()
            db=sqlite3.connect(snap/"store.db");init(db)
            sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
            db.execute("INSERT INTO episodes VALUES(?,1,?,?)",(sid,sha(a),"telegram:"+sha(a)))
            db.execute("INSERT INTO telegram_audio VALUES(?,1,'a','unique-a','-1002',1)",(sid,))
            db.execute("INSERT INTO video_assets VALUES(?,1,?,'v','unique-v','-1002',2)",(sid,sha(b)))
            db.commit();rows=remote_rows(db);db.close()
            self.assertEqual(len(rows),2)
            self.assertEqual(backup_remote(rows,root/"remote-media",lambda f:{"a":a,"v":b}[f]),2)
            self.assertEqual(backup_remote(rows,root/"remote-media",lambda f:self.fail("duplicate download")),2)
            manifest={"episodes":1,"telegram_references":1,"remote_media_complete":True,"remote_media_count":2,"database_sha256":digest(snap/"store.db")}
            (snap/"manifest.json").write_text(json.dumps(manifest))
            inspect(snap)
            result=restore(snap,root/"restored")
            self.assertEqual(result["remote_media_verified"],2)
            self.assertEqual((root/"restored"/"remote-media"/(sha(b)+".bin")).read_bytes(),b)
            (root/"remote-media"/(sha(a)+".bin")).write_bytes(b"corrupted")
            with self.assertRaises(ValueError):inspect(snap)
            with self.assertRaises(ValueError):backup_remote(rows,root/"bad",lambda f:b"wrong")
