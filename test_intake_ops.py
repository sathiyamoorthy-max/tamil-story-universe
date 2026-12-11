import sqlite3,unittest
from unittest.mock import patch
from datetime import datetime
import urllib.error
from store import init
from media_controls import create_series,license_series
from intake_ops import enabled,set_enabled,defer,failure,retry,gaps,digest
class IntakeOps(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","OWNER_INTAKE_DIGEST_ENABLED":"true"})
    def test_pause_gaps_retry_digest(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=create_series(db,10,"Operations fixture","original","Own rights")
        license_series(db,10,sid,True)
        with db:
            for n in (1,3,6):
                db.execute("INSERT INTO episodes VALUES(?,?,?,?)",(sid,n,str(n)*64,"fixture"))
            db.execute("INSERT INTO expected_episodes VALUES(?,8)",(sid,))
            for n in (1,2,3):
                db.execute("INSERT INTO telegram_inbox(chat,message,caption,file_id,file_unique,size,protected) VALUES(?,?,?,?,?,?,0)",("-1001",n,"Test",str(n),str(n),10))
        x=gaps(db,sid,"audio");self.assertEqual((x["gaps"],x["ranges"],x["expected_beyond"]),(3,[(2,2),(4,5)],1))
        rows=db.execute("SELECT * FROM telegram_inbox ORDER BY message").fetchall()
        with self.assertRaises(ValueError):set_enabled(db,11,sid,False)
        set_enabled(db,10,sid,False);self.assertFalse(enabled(db,sid));self.assertTrue(defer(db,rows[0],sid))
        set_enabled(db,10,sid,True);self.assertTrue(enabled(db,sid))
        self.assertEqual(db.execute("SELECT state FROM telegram_inbox WHERE message=1").fetchone()[0],"queued")
        failure(db,rows[1],urllib.error.URLError("offline"))
        with self.assertRaises(ValueError):retry(db,11,"-1001",2)
        retry(db,10,"-1001",2)
        failure(db,rows[1],ValueError("Ambiguous story or episode"))
        retry(db,10,"-1001",2)
        failure(db,rows[1],ValueError("Protected external source; request publisher delivery"))
        with self.assertRaises(ValueError):retry(db,10,"-1001",2)
        with db:db.execute("UPDATE telegram_inbox SET state='copying' WHERE message=3")
        failure(db,rows[2],TimeoutError())
        self.assertEqual(db.execute("SELECT state FROM telegram_inbox WHERE message=3").fetchone()[0],"copying")
        with self.assertRaises(ValueError):retry(db,10,"-1001",3)
        calls=[]
        def call(method,**data):calls.append((method,data))
        now=datetime(2026,12,11,19,1)
        self.assertTrue(digest(db,call,now));self.assertFalse(digest(db,call,now))
        self.assertEqual(calls[0][1]["chat_id"],10)
