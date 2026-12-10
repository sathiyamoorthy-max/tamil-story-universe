import unittest,sqlite3,hashlib
from unittest.mock import patch
from store import init
from media_controls import create_series,license_series,set_route
from telegram_vault import enqueue,process
from episode_versions import replace_from_queue,rollback,list_versions,current
class EpisodeVersionTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","TELEGRAM_VAULT_ENABLED":"true","TELEGRAM_VAULT_CHAT_ID":"-1002","TELEGRAM_STORY_CHANNELS_JSON":"{}","TELEGRAM_VAULT_SOURCES_JSON":"{}"})
    def test_replace_and_restore(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=create_series(db,10,"Versioned original","original","own fixture")
        license_series(db,10,sid,True)
        def call(method,**kw):
            if method=="getChat":return {"id":int(kw["chat_id"]),"type":"channel"}
            if method=="getMe":return {"id":99}
            if method=="getChatMember":return {"status":"administrator","can_post_messages":True}
            raise AssertionError(method)
        set_route(db,10,sid,"-1003","fixture",call)
        sha=lambda data:hashlib.sha256(data).hexdigest()
        def upload(n,f):
            self.assertTrue(enqueue(db,{"chat":{"id":-1003},"message_id":n,"caption":"Episode 1","audio":{"file_id":f,"file_unique_id":f,"file_size":3}}))
        upload(1,"old");process(db,db.execute("SELECT * FROM telegram_inbox WHERE message=1").fetchone(),call,lambda f:b"old",lambda x:(sha(x),"a"*64))
        upload(2,"new")
        db.execute("UPDATE telegram_inbox SET state='review' WHERE message=2");db.commit()
        probe=lambda d,k:(sha(d),"audio/mpeg","b"*64)
        with self.assertRaises(ValueError):replace_from_queue(db,11,sid,"audio",1,"-1003",2,"fix",lambda f:b"new",probe)
        replace_from_queue(db,10,sid,"audio",1,"-1003",2,"fix",lambda f:b"new",probe)
        self.assertEqual(current(db,sid,"audio",1)["digest"],sha(b"new"))
        v=list_versions(db,10,sid,"audio",1)[0]["id"]
        with self.assertRaises(ValueError):rollback(db,10,sid,"audio",1,v,"restore",lambda f:b"bad")
        rollback(db,10,sid,"audio",1,v,"restore",lambda f:b"old")
        self.assertEqual(current(db,sid,"audio",1)["digest"],sha(b"old"))
        self.assertEqual(len(list_versions(db,10,sid,"audio",1)),2)
