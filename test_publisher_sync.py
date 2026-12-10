import sqlite3,unittest,hmac,hashlib
from store import init
from source_trust import canonical
from publisher_sync import apply,story_id
class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:");init(self.db)
        self.key="secret"*8
    def sign(self,obj):
        obj["signature"]=hmac.new(self.key.encode(),canonical(obj),hashlib.sha256).hexdigest();return obj
    def test_namespace_and_rights(self):
        a={"external_id":"one","title":"Example","kind":"human","plan":"monthly","price":30,"expected_episodes":[1,2]}
        f=self.sign({"publisher":"partner","generated_at":100,"catalogue":[a],"episodes":[]})
        self.assertEqual(apply(self.db,f,"partner",self.key,"example.com","","/unused",now=100)["catalogue"],1)
        sid=story_id("partner","one")
        self.assertEqual(self.db.execute("SELECT licensed FROM stories WHERE id=?",(sid,)).fetchone()[0],0)
        self.assertNotEqual(sid,story_id("other","one"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM expected_episodes WHERE story_id=?",(sid,)).fetchone()[0],2)
        with self.assertRaises(ValueError):apply(self.db,dict(f,publisher="fake"),"partner",self.key,"example.com","","/unused",now=100)
