import unittest,sqlite3,json,hashlib
from unittest.mock import patch
from store import init,allowed
from media_controls import create_series,license_series,hide_episode,inventory,set_route
from telegram_vault import enqueue,process,playback
class MediaControlsTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11","TELEGRAM_VAULT_ENABLED":"true","TELEGRAM_VAULT_CHAT_ID":"-1002","TELEGRAM_STORY_CHANNELS_JSON":"{}","TELEGRAM_VAULT_SOURCES_JSON":"{}"})
    def test_draft_routes_and_visibility(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=create_series(db,10,"Original Test Series","original","own fixture")
        other=create_series(db,10,"Other Test Series","original","own fixture")
        self.assertEqual(db.execute("SELECT licensed FROM stories WHERE id=?",(sid,)).fetchone()[0],0)
        with self.assertRaises(ValueError):license_series(db,11,sid,True)
        license_series(db,10,sid,True)
        def call(method,**kw):
            if method=="getChat":return {"id":int(kw["chat_id"]),"type":"channel"}
            if method=="getMe":return {"id":99}
            if method=="getChatMember":return {"status":"administrator","can_post_messages":True}
            raise AssertionError(method)
        set_route(db,10,sid,"-1003","own fixture",call)
        data=b"fixture";sha=hashlib.sha256(data).hexdigest()
        msg={"chat":{"id":-1003},"message_id":1,"caption":"Episode 1","audio":{"file_id":"f","file_unique_id":"u","file_size":7},"has_protected_content":True}
        self.assertTrue(enqueue(db,msg))
        process(db,db.execute("SELECT * FROM telegram_inbox").fetchone(),call,lambda _:data,lambda _:(sha,"b"*64))
        set_route(db,10,sid,"-1004","own fixture",call)
        self.assertFalse(enqueue(db,dict(msg,message_id=2)))
        with self.assertRaises(ValueError):set_route(db,10,other,"-1003","own fixture",call)
        with patch("telegram_vault.fetch_audio",return_value=data):
            self.assertEqual(playback(db,sid,1,sha).read(),data)
            hide_episode(db,10,sid,"audio",1,True,"wrong episode")
            self.assertEqual([r["state"] for r in inventory(db,10,sid,"audio",1,2)],["hidden","missing"])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM visible_audio").fetchone()[0],0)
            with self.assertRaises(ValueError):playback(db,sid,1,sha)
            hide_episode(db,10,sid,"audio",1,False,"reviewed")
            self.assertEqual(playback(db,sid,1,sha).read(),data)
        with self.assertRaises(ValueError):set_route(db,10,sid,"-1005","own fixture",lambda m,**k:{"id":-1005,"type":"channel","username":"public"})
