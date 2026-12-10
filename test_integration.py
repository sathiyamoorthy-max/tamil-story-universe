import unittest,os,tempfile,sqlite3,importlib.util
from pathlib import Path
from store import init,allowed,settle,refund,claim_daily

class ExtraRules(unittest.TestCase):
    def test_checkin_and_refund(self):
        with sqlite3.connect(":memory:") as db:
            db.row_factory=sqlite3.Row;init(db)
            sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
            db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
            db.execute("INSERT INTO orders VALUES('order',1,?,10,0,0)",(sid,));db.commit()
            self.assertTrue(settle(db,"order",1,10,"charge",100))
            self.assertTrue(allowed(db,1,sid,101))
            refund(db,"charge",1)
            self.assertFalse(allowed(db,1,sid,101))
            self.assertFalse(settle(db,"order",1,10,"charge",102))
            self.assertEqual(claim_daily(db,1,"2026-12-10"),5)
            self.assertEqual(claim_daily(db,1,"2026-12-10"),5)
            self.assertEqual(claim_daily(db,1,"2026-12-11"),10)

@unittest.skipUnless(importlib.util.find_spec("flask"),"Flask not installed on host")
class WebTests(unittest.TestCase):
    def test_access(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["APP_SECRET"]="x"*64
            os.environ["STORY_DB"]=str(Path(d)/"test.db")
            os.environ["MEDIA_ROOT"]=d
            import app
            with app.app.test_client() as client:
                self.assertEqual(client.get("/health").status_code,200)
                self.assertEqual(client.get("/api/stories").status_code,401)
                self.assertEqual(client.post("/login",json={"initData":"invalid"}).status_code,401)
                with client.session_transaction() as session:
                    session["uid"]=123;session["until"]=4102444800
                self.assertEqual(client.get("/api/stories").status_code,200)
                self.assertEqual(client.get("/listen/unknown/1").status_code,403)
                self.assertEqual(client.get("/api/admin/report").status_code,403)
                self.assertEqual(client.post("/api/checkin").status_code,403)
                self.assertEqual(client.post("/api/checkin",headers={"X-Story-Action":"checkin"}).json["points"],5)
