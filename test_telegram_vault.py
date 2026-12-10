import sqlite3,unittest,json
from unittest.mock import patch
from store import init,allowed
from telegram_vault import enqueue,parse,process
class VaultTests(unittest.TestCase):
    def test_vault(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,));db.commit()
        source={"-1001":{"rights_reference":"contract-fixture","aliases":{"Avatar":sid}}}
        env={"TELEGRAM_VAULT_ENABLED":"true","TELEGRAM_VAULT_CHAT_ID":"-1002","TELEGRAM_VAULT_SOURCES_JSON":json.dumps(source)}
        m={"chat":{"id":-1001},"message_id":1,"caption":"Avatar - Episode 10","audio":{"file_id":"x","file_unique_id":"u","file_size":10}}
        calls=[]
        def call(method,**kw):calls.append((method,kw));return {"message_id":99}
        with patch.dict("os.environ",env):
            self.assertEqual(parse("Avatar - Episode 10",{"Avatar":sid}),(sid,10))
            with self.assertRaises(ValueError):parse("Avatar 1-10",{"Avatar":sid})
            self.assertTrue(enqueue(db,m));self.assertTrue(enqueue(db,m))
            row=db.execute("SELECT * FROM telegram_inbox").fetchone()
            process(db,row,call,lambda f:b"test",lambda x:("a"*64,"b"*64))
            self.assertEqual(len(calls),1)
            self.assertTrue(calls[0][1]["protect_content"])
            self.assertEqual(db.execute("SELECT number FROM episodes WHERE story_id=?",(sid,)).fetchone()[0],10)
            self.assertFalse(allowed(db,1,sid))
            db.execute("INSERT INTO grants(user_id,story_id,charge) VALUES(1,?,'paid')",(sid,));db.commit()
            self.assertTrue(allowed(db,1,sid));self.assertFalse(allowed(db,2,sid))
            m.update(message_id=2,caption="Avatar - Episode 11",has_protected_content=True)
            enqueue(db,m);row=db.execute("SELECT * FROM telegram_inbox WHERE message=2").fetchone()
            with self.assertRaises(ValueError):process(db,row,call,lambda f:b"test",lambda x:("c"*64,"d"*64))
            self.assertEqual(len(calls),1)

    def test_remote_backup_metadata(self):
        import tempfile,hashlib
        from pathlib import Path
        from backup_restore import inspect,restore,digest
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);snap=root/"snapshot";snap.mkdir()
            db=sqlite3.connect(snap/"store.db");init(db)
            sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
            sha="a"*64
            db.execute("INSERT INTO episodes VALUES(?,1,?,?)",(sid,sha,"telegram:"+sha))
            db.execute("INSERT INTO telegram_audio VALUES(?,1,'file','unique','-1002',1)",(sid,))
            db.commit();db.close()
            (snap/"manifest.json").write_text(json.dumps({"episodes":1,"telegram_references":1,"database_sha256":digest(snap/"store.db")}))
            _,records,m=inspect(snap)
            self.assertEqual(records,[])
            self.assertEqual(restore(snap,root/"restored")["telegram_references_only"],1)
