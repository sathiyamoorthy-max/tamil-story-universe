import unittest,os,tempfile,sqlite3,importlib.util,re,shutil,subprocess
from pathlib import Path
from unittest.mock import patch
from store import init
from release_services import set_preview
from media_controls import hide_episode
class MiniAppSyntaxTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node unavailable")
    def test_inline_script(self):
        html=Path(__file__).with_name("miniapp.html").read_text()
        scripts=re.findall(r"<script(?:\s[^>]*)?>(.*?)</script>",html,re.S)
        with tempfile.TemporaryDirectory() as d:
            for i,s in enumerate(scripts):
                if s.strip():
                    file=Path(d)/f"script{i}.js";file.write_text(s)
                    subprocess.run(["node","--check",str(file)],check=True,capture_output=True)
@unittest.skipUnless(importlib.util.find_spec("flask"),"Flask unavailable")
class PreviewHTTPTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","ONE_SESSION_ENABLED":"false"})
    def test_http_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);path=root/"test.db"
            with patch.dict("os.environ",{"APP_SECRET":"z"*64,"STORY_DB":str(path),"MEDIA_ROOT":d}):
                import app
            with patch.object(app,"DB",str(path)),patch.object(app,"MEDIA",root):
                with app.db() as db:
                    init(db)
                    sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
                    db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
                    for n in (1,2):
                        (root/f"{n}.mp3").write_bytes(b"fixture"+str(n).encode())
                        db.execute("INSERT INTO episodes VALUES(?,?,?,?)",(sid,n,str(n),f"{n}.mp3"))
                    db.commit();set_preview(db,10,sid,"audio",1,True)
                with app.app.test_client() as client:
                    url="/listen/"+sid
                    self.assertEqual(client.get(url+"/1?preview=1").status_code,401)
                    with client.session_transaction() as s:s.update(uid=123,until=4102444800,method="telegram")
                    self.assertEqual(client.get(url+"/1").status_code,403)
                    self.assertEqual(client.get(url+"/2?preview=1").status_code,403)
                    self.assertEqual(client.get("/api/episodes/"+sid).status_code,403)
                    self.assertEqual(client.get(url+"/1?preview=1").data,b"fixture1")
                    self.assertFalse(client.get("/api/access/"+sid+"?kind=audio&number=1").json["allowed"])
                    self.assertTrue(client.get("/api/access/"+sid+"?kind=audio&number=1&preview=1").json["allowed"])
                    with app.db() as db:hide_episode(db,10,sid,"audio",1,True,"fixture")
                    self.assertEqual(client.get(url+"/1?preview=1").status_code,403)
