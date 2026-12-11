import sqlite3,unittest
from unittest.mock import patch
from store import init
import media_controls as media
import native_menu as menu
from owner_media_intake import queue,handle
from telegram_vault import process
class OwnerIntake(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","TELEGRAM_VAULT_ENABLED":"true","TELEGRAM_VAULT_CHAT_ID":"-1002","TELEGRAM_STORY_CHANNELS_JSON":"{}","TELEGRAM_VAULT_SOURCES_JSON":"{}"})
    def test_owner_only_and_storage(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=media.create_series(db,10,"Own fixture","original","Own rights")
        media.license_series(db,10,sid,True)
        def api(method,**kw):
            if method=="getChat":return {"id":-1003,"type":"channel"}
            if method=="getMe":return {"id":1}
            if method=="getChatMember":return {"status":"administrator","can_post_messages":True}
            return {"message_id":99}
        media.set_route(db,10,sid,"-1003","Own archive",api)
        m={"chat":{"id":10,"type":"private"},"from":{"id":10},"message_id":1,"audio":{"file_id":"a","file_unique_id":"u","file_size":10,"title":"Ep 1 - Intro","performer":"Own fixture"}}
        with self.assertRaises(ValueError):queue(db,11,sid,m)
        with self.assertRaises(ValueError):queue(db,10,sid,dict(m,has_protected_content=True))
        with self.assertRaises(ValueError):queue(db,10,sid,dict(m,audio=dict(m["audio"],performer="Other")))
        calls=[]
        def send(method,**kw):calls.append((method,kw))
        with self.assertRaises(ValueError):menu.action(db,11,send,"upload:"+sid)
        menu.action(db,10,send,"upload:"+sid)
        self.assertTrue(handle(db,10,m,send))
        self.assertEqual(queue(db,10,sid,m),(1,False))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM telegram_inbox").fetchone()[0],1)
        r=db.execute("SELECT * FROM telegram_inbox").fetchone()
        def copy(method,**kw):
            self.assertEqual(method,"copyMessage");self.assertEqual(kw["chat_id"],"-1003");self.assertTrue(kw["protect_content"]);return {"message_id":99}
        process(db,r,copy,lambda f:b"test",lambda x:("a"*64,"b"*64))
        self.assertEqual(db.execute("SELECT number FROM telegram_audio WHERE story_id=?",(sid,)).fetchone()[0],1)
        self.assertFalse(handle(db,11,m,send))

    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","TELEGRAM_VAULT_ENABLED":"true","TELEGRAM_VAULT_CHAT_ID":"-1002","TELEGRAM_STORY_CHANNELS_JSON":"{}","TELEGRAM_VAULT_SOURCES_JSON":"{}"})
    def test_auto_route_without_upload_session(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        a=media.create_series(db,10,"First fixture","original","Own rights")
        b=media.create_series(db,10,"Second fixture","original","Own rights")
        for sid,target in [(a,-1003),(b,-1004)]:
            media.license_series(db,10,sid,True)
            def api(method,**kw):
                if method=="getChat":return {"id":target,"type":"channel"}
                if method=="getMe":return {"id":1}
                if method=="getChatMember":return {"status":"administrator","can_post_messages":True}
                raise AssertionError(method)
            media.set_route(db,10,sid,str(target),"Own archive",api)
        calls=[]
        def send(method,**kw):calls.append((method,kw))
        def message(mid,caption,**extra):
            return dict({"chat":{"id":10,"type":"private"},"from":{"id":10},"message_id":mid,"caption":caption,"audio":{"file_id":str(mid),"file_unique_id":"unique"+str(mid),"file_size":10}},**extra)
        self.assertTrue(handle(db,10,message(1,"First fixture - Episode 5"),send))
        self.assertTrue(handle(db,10,message(2,"Second fixture - Episode 7"),send))
        self.assertEqual([tuple(x) for x in db.execute("SELECT story_id,number,destination FROM owner_media_intake ORDER BY message")],[(a,5,"-1003"),(b,7,"-1004")])
        handle(db,10,message(3,"Episode 8"),send)
        handle(db,10,message(4,"First fixture - Episode 9",has_protected_content=True),send)
        handle(db,10,message(5,"Unknown - Episode 1"),send)
        self.assertFalse(handle(db,11,message(6,"First fixture - Episode 1"),send))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM telegram_inbox").fetchone()[0],2)
        self.assertTrue(handle(db,10,message(1,"First fixture - Episode 5"),send))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM telegram_inbox").fetchone()[0],2)
