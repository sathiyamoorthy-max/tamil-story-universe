import tempfile,unittest,sqlite3,json,hashlib
from pathlib import Path
from backup_restore import inspect,restore,digest
from store import init,allowed
class RecoveryAndCapacityTests(unittest.TestCase):
    def test_restore_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);snap=root/"snapshot";snap.mkdir();media=root/"media";media.mkdir()
            payload=b"synthetic test audio bytes";sha=hashlib.sha256(payload).hexdigest()
            (media/(sha+".mp3")).write_bytes(payload)
            db=sqlite3.connect(snap/"store.db");init(db)
            sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
            db.execute("INSERT INTO episodes VALUES(?,1,?,?)",(sid,sha,sha+".mp3"));db.commit();db.close()
            (snap/"manifest.json").write_text(json.dumps({"episodes":1,"database_sha256":digest(snap/"store.db")}))
            dest=root/"restored"
            self.assertEqual(restore(snap,dest)["episodes"],1)
            self.assertEqual((dest/"media"/(sha+".mp3")).read_bytes(),payload)
            with self.assertRaises(FileExistsError): restore(snap,dest)
            (media/(sha+".mp3")).write_bytes(b"corrupt")
            with self.assertRaises(ValueError): inspect(snap)
    def test_synthetic_catalogue_capacity(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        db.executemany("INSERT INTO stories(id,title,kind,plan,price,licensed) VALUES(?,?,'ai','lifetime',40,1)",((f"load-{i}",f"Synthetic test {i}") for i in range(1200)))
        db.executemany("INSERT INTO episodes VALUES(?,?,?,?)",((f"load-{i}",n,f"test-{i}-{n}",f"{i}-{n}.mp3") for i in range(1200) for n in range(1,11)))
        db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(1,'load-999',NULL,'single')")
        db.commit()
        self.assertEqual(db.execute("SELECT COUNT(*) FROM episodes WHERE story_id LIKE 'load-%'").fetchone()[0],12000)
        self.assertTrue(allowed(db,1,"load-999"))
        self.assertFalse(allowed(db,1,"load-998"))
        self.assertFalse(allowed(db,2,"load-999"))
