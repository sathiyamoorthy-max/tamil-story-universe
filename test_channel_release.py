"""Offline Bot API/MTProto fixtures, SQLite restarts, real short FFmpeg tracks."""
import asyncio
from contextlib import closing
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import channel_sync as sync
import history_bridge
import history_reader
import media_controls
import native_delivery
import native_menu
import store
import telegram_vault


class ChannelRelease(unittest.TestCase):
    def setUp(self):
        self.tmp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,dict(OWNER_TELEGRAM_ID="10",TSU_RELEASE_MODE="bot-only",
                TELEGRAM_BOT_TOKEN="123456:fixture",TELEGRAM_VAULT_ENABLED="true",TELEGRAM_VAULT_CHAT_ID="-100900",
                LIVE_PAYMENTS_ENABLED="false",STORY_DB=str(self.tmp/"test.db")),clear=True))
        self.db=self.enterContext(closing(store.connect(os.environ["STORY_DB"])))
        store.init(self.db)
        self.chat="-100123"
        self.calls=[]
        self.protected=False
        self.messages={}
        spec=importlib.util.spec_from_file_location("test_channel_bot",Path(__file__).with_name("bot.py"))
        self.bot=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.bot)
        self.bot.call=self.call

    def call(self,method,**kw):
        self.calls.append((method,kw))
        if method=="getMe":return {"id":123456}
        if method=="getChat":
            return dict(id=int(kw["chat_id"]),title="AVATAR",type="channel",has_protected_content=self.protected,
                        photo={"big_file_id":"COVER_FICTURE"})
        if method=="getChatMember":return {"status":"administrator","can_post_messages":True}
        if method=="answerCallbackQuery":return True
        if method=="forwardMessage":
            mid=kw["message_id"]
            self.assertTrue(kw["protect_content"])
            return dict(self.messages[mid],message_id=mid+10000,chat={"id":-100900},
                        forward_origin={"type":"channel","chat":{"id":int(self.chat)},"message_id":mid})
        for row in kw.get("reply_markup",{}).get("inline_keyboard",[]):
            for b in row:self.assertLessEqual(len(b["callback_data"].encode()),64)
        return {"chat":{"id":kw["chat_id"]},"message_id":len(self.calls),"text":kw.get("text","")}

    def text(self,text,uid=10,mid=1):
        self.bot.handle({"message":{"message_id":mid,"from":{"id":uid},"chat":{"id":uid,"type":"private"},"text":text}},self.db)

    def click(self,data,uid=10):
        self.bot.handle({"callback_query":{"id":str(len(self.calls)),"from":{"id":uid},
            "message":{"chat":{"id":uid,"type":"private"}},"data":data}},self.db)

    def buttons(self):
        return [b["callback_data"] for row in self.calls[-1][1]["reply_markup"]["inline_keyboard"] for b in row]

    def connect(self):
        self.click("nav:connect")
        self.text("https://t.me/c/123/7")
        confirm=next(b for b in self.buttons() if "rightsok:" in b)
        self.click(confirm,12)
        self.assertEqual(sync.source(self.db,self.chat)["state"],"permission")
        self.click(confirm)
        link=sync.source(self.db,self.chat)
        self.assertEqual(link["state"],"ready")
        self.sid=link["sid"]
        self.assertEqual(self.db.execute("SELECT count(*) FROM stories WHERE title='AVATAR'").fetchone()[0],1)
        self.assertEqual(telegram_vault.story_routes("-100900",self.db).get(self.sid,"-100900"),"-100900")
        return link

    def post(self,mid,n,kind="audio",size=3000):
        return dict(message_id=mid,chat={"id":int(self.chat)},caption=f"AVATAR · Ep {n}",
                    **{kind:dict(file_id="F_"+str(mid),file_unique_id="U_"+str(mid),file_size=size,
                                 title="Episode "+str(n),duration=45)})

    def page(self,posts,done=True,ceiling=None):
        self.messages.update({r["message_id"]:r for r in posts})
        link=sync.source(self.db,self.chat)
        return history_bridge.handle(self.db,dict(op="page",actor=10,chat=self.chat,generation=link["generation"],
            cursor=link["cursor"],ceiling=ceiling or posts[-1]["message_id"],ids=[r["message_id"] for r in posts],posts=posts,done=done))

    def test_connect_once_reuse_and_reset(self):
        self.connect()
        self.click("nav:connect")
        self.text(self.chat)
        self.assertNotIn("rightsok",str(self.buttons()))
        self.click("nav:bulkconnect")
        self.text("/start")
        self.assertFalse(self.db.execute("SELECT * FROM native_menu_state").fetchone())
        self.click("nav:connect")
        self.text("http://bad.example/token")
        self.click("nav:home")
        self.assertFalse(self.db.execute("SELECT * FROM native_menu_state").fetchone())
        for entry in ("https://t.me/+invite","https://evil.example/c/123/77","https://t.me/c/123/0"):
            with self.assertRaises(ValueError):sync.channel_id(entry)
        self.assertEqual(sync.channel_id("https://t.me/Channel_One/12"),"@channel_one")
        self.assertEqual(sync.channel_id("t.me/c/123/9/3"),self.chat)

    def test_batch_100_guard_and_held_channels(self):
        batch=sync.submit(self.db,10,"\n".join("-100"+str(n) for n in range(500,600)),True)
        self.assertEqual(self.db.execute("SELECT count(*) FROM channel_connections").fetchone()[0],100)
        for _ in range(100):self.assertTrue(sync.connect_next(self.db,self.call,batch))
        links,key=sync.pending(self.db,10,batch)
        self.assertEqual(len(links),100)
        with self.assertRaises(ValueError):sync.authorize(self.db,10,batch,"wrong")
        self.assertEqual(sync.authorize(self.db,10,batch,key),100)
        with self.assertRaises(ValueError):sync.authorize(self.db,10,batch,key)
        with self.assertRaises(ValueError):sync.submit(self.db,12,self.chat,False)
        with self.assertRaises(ValueError):sync.resolve(self.db,10,"-100900",batch,self.call)
        self.protected=True
        with self.assertRaises(ValueError):sync.resolve(self.db,10,self.chat,batch,self.call)

    def test_metadata_gap_restart_duplicates_and_ambiguity(self):
        self.connect()
        self.page([self.post(1,1),self.post(2,2)],False,8)
        with closing(store.connect(os.environ["STORY_DB"])) as other:
            store.init(other)
            self.assertEqual(sync.source(other,self.chat)["cursor"],2)
            with self.assertRaises(ValueError):sync.history_page(other,self.chat,1,0,8,[2],[],False)
        self.page([self.post(3,2),self.post(4,3400),dict(self.post(5,3),caption="Episode 8"),
                   dict(self.post(6,4),caption="Season 2 · Ep 4"),self.post(7,1,"video"),
                   dict(self.post(8,5),has_protected_content=True)])
        result=sync.inventory(self.db,10,self.chat,"audio")
        self.assertEqual([result[k] for k in ("detected","indexed","duplicates","latest","held","missing","imported")],
                         [7,3,1,3400,3,3397,0])
        self.assertEqual(result["gaps"],["3–3399"])
        self.assertFalse(any(x in ("forwardMessage","getFile") for x,_ in self.calls))
        self.assertEqual(sync.start(self.db,10,self.chat,"file-copy","audio"),2)
        self.assertEqual(sync.start(self.db,10,self.chat,"save-pro","audio"),0)
        with self.assertRaises(ValueError):history_bridge.handle(self.db,dict(op="next",actor=12))
        sync.control(self.db,10,self.chat,"sync")
        self.page([self.post(10,4)])
        self.assertEqual(sync.inventory(self.db,10,self.chat,"audio")["indexed"],1)

    def test_history_to_vault_and_real_audio_video_access(self):
        self.connect()
        tracks={}
        posts=[]
        for mid,kind in enumerate(("audio","video"),1):
            path=self.tmp/("clip.mp3" if kind=="audio" else "clip.mp4")
            args=["-i","sine=frequency=640","-codec:a","libmp3lame"] if mid==1 else [
                "-i","color=blue:s=96x96:r=10","-c:v","libx264","-threads","1","-pix_fmt","yuv420p"]
            subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi",*args,"-t","0.4",str(path)],check=True)
            tracks["F_"+str(mid)]=path.read_bytes()
            posts.append(self.post(mid,1,kind,path.stat().st_size))
        self.page(posts)
        for adapter,kind in (("file-copy","audio"),("save-pro","video")):
            self.click("nav:import:"+adapter+":"+self.chat+":"+kind)
            sync.process_one(self.db,self.call,tracks.__getitem__)
            self.assertEqual(self.db.execute("SELECT state FROM channel_jobs WHERE adapter=?",(adapter,)).fetchone()[0],"stored")
            self.assertEqual(sync.inventory(self.db,10,self.chat,kind)["playable"],1)
        self.assertEqual(sum(m=="forwardMessage" for m,k in self.calls),2)
        self.click("nav:giftto:"+self.sid)
        self.text("12")
        self.click(next(x for x in self.buttons() if x.endswith(":regular")))
        self.click(next(x for x in self.buttons() if x.endswith(":7")))
        self.click(self.buttons()[0])
        for fmt in ("a","v"):
            self.click("story:"+self.sid,12)
            self.assertEqual(self.calls[-1][0],"sendPhoto")
            self.click(next(x for x in self.buttons() if x.startswith("eps:"+fmt)),12)
            self.text("1",12,ord(fmt))
            self.assertTrue(self.calls[-1][1]["protect_content"])
        self.assertEqual(sum(m in ("sendAudio","sendVideo") for m,k in self.calls),2)
        sync.control(self.db,10,self.chat,"pause")
        with self.assertRaises(ValueError):native_delivery.authorized(self.db,12,self.sid,"audio",1)
        sync.control(self.db,10,self.chat,"resume")
        with self.db:self.db.execute("UPDATE grants SET expires=1")
        self.text("1",12,11)
        self.click("ep:a:"+self.sid+":1",13)
        self.assertEqual(sum(m in ("sendAudio","sendVideo") for m,k in self.calls),2)

    def test_pause_retry_unknown_forward_never_replayed(self):
        self.connect()
        self.page([self.post(1,1)])
        sync.start(self.db,10,self.chat,"file-copy","audio")
        sync.control(self.db,10,self.chat,"pause")
        attempts=[]
        def fail(method,**kw):
            if method=="forwardMessage":
                attempts.append(1)
                raise TimeoutError()
            return self.call(method,**kw)
        sync.process_one(self.db,fail)
        self.assertFalse(attempts)
        sync.control(self.db,10,self.chat,"resume")
        sync.process_one(self.db,fail)
        sync.control(self.db,10,self.chat,"retry")
        sync.process_one(self.db,fail)
        self.assertEqual(attempts,[1])
        self.assertEqual(self.db.execute("SELECT state FROM channel_jobs").fetchone()[0],"uncertain")

    def test_new_post_and_customer_ten_navigation(self):
        self.connect()
        m=self.post(24,24)
        m.pop("caption")
        m["audio"].update(title="",file_name="Avatar_Ep_024.mp3")
        for _ in range(2):self.bot.handle({"channel_post":m},self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM telegram_inbox").fetchone()[0],1)
        with self.db:
            self.db.execute("INSERT INTO grants VALUES(12,?,NULL,'test',0)",(self.sid,))
            for n in [*range(1,21),505]:
                self.db.execute("INSERT INTO episodes VALUES(?,?,?,?)",(self.sid,n,str(n),"telegram:"+str(n)))
                self.db.execute("INSERT INTO telegram_audio VALUES(?,?,?,?,?,?)",(self.sid,n,"A"+str(n),str(n),"-100900",n))
                self.db.execute("INSERT INTO video_assets VALUES(?,?,?,?,?,?,?)",(self.sid,n,str(n),"V"+str(n),str(n),"-100900",n))
        self.click("story:"+self.sid,12)
        self.click(next(x for x in self.buttons() if x.startswith("eps:v:")),12)
        self.text("1-10",12,7)
        self.assertEqual(sum(b.startswith("ep:v:") for b in self.buttons()),11)
        self.click(next(x for x in self.buttons() if x.endswith(":11:20")),12)
        self.assertIn("11–20",str(self.calls[-1]))
        self.assertTrue(any(x.endswith(":1:10") for x in self.buttons()))
        self.text("505",12,8)
        self.text("505",12,8)
        self.assertEqual([v["video"] for m,v in self.calls if m=="sendVideo"],["V505"])
        self.text("11-20",12,9)
        self.assertIn("தொடர · 505",str(self.calls[-1]))
        self.click("nav:home",12)
        self.assertIsNone(self.db.execute("SELECT 1 FROM native_media_selection").fetchone())

    def test_final_overlap_is_trimmed_and_empty_progress_is_refused(self):
        class Overlap:
            def __init__(self,ids):self.ids=ids
            async def iter_messages(self,peer,**kw):
                for mid in self.ids:yield SimpleNamespace(file=None,id=mid)
        peer=SimpleNamespace(id=123,broadcast=True)
        job=dict(chat=self.chat,cursor=205,generation=1,ceiling=207)
        page=asyncio.run(history_reader.scan(Overlap([200,203,205,206,207]),peer,job))
        self.assertEqual(page["ids"],[206,207])
        self.assertTrue(page["done"])
        for ids in ([],[200,205],[206,206],[208]):
            with self.assertRaises(ValueError):asyncio.run(history_reader.scan(Overlap(ids),peer,job))
        self.connect()
        self.page([self.post(1,1)],False,10)
        for ids,ceiling in (([],10),([5],10),([5],5)):
            with self.assertRaises(ValueError):sync.history_page(self.db,self.chat,1,1,ceiling,ids,[],True)
        self.assertEqual(sync.source(self.db,self.chat)["cursor"],1)

    def test_dedicated_environment_storage_survives_authorization_and_reconnect(self):
        self.connect()
        with self.db:self.db.execute("DELETE FROM managed_vault_routes WHERE story_id=?",(self.sid,))
        import json
        with patch.dict(os.environ,{"TELEGRAM_STORY_CHANNELS_JSON":json.dumps({self.sid:"-100777"})}):
            sync.resolve(self.db,10,self.chat,"demo",self.call)
            self.assertEqual(sync.destination(self.db,self.chat,self.sid),"-100777")
            self.assertFalse(self.db.execute("SELECT 1 FROM managed_vault_routes").fetchone())

    def test_bounded_owner_import_selection(self):
        self.connect()
        self.page([self.post(i,i) for i in range(1,26)])
        for adapter,span,expected in (("file-copy","11-20",list(range(11,21))),("save-pro","5",[5])):
            self.click("nav:import:"+adapter+":"+self.chat)
            pick=next(k for k in self.buttons() if "pickcopy" in k and k.endswith(":audio"))
            self.click(pick,12)
            self.assertFalse(self.db.execute("SELECT 1 FROM native_menu_state WHERE user_id=12").fetchone())
            self.click(pick)
            self.text("1-19")
            self.assertFalse(self.db.execute("SELECT 1 FROM channel_jobs WHERE adapter=?",(adapter,)).fetchone())
            self.text(span)
            numbers=[r[0] for r in self.db.execute("SELECT number FROM channel_jobs WHERE adapter=? ORDER BY number",(adapter,))]
            self.assertEqual(numbers,expected)
            self.assertFalse(self.db.execute("SELECT 1 FROM native_menu_state").fetchone())
        self.assertEqual(sync.start(self.db,10,self.chat,"file-copy","audio",interval=(5,5)),0)

    def test_read_only_metadata_reader(self):
        class Fixture:
            async def get_messages(self,*args,**kw):return [SimpleNamespace(id=5000)]
            async def iter_messages(self,peer,**kw):
                assert kw==dict(reverse=True,min_id=0,max_id=5001,limit=100)
                for mid in (8,5000):
                    file=SimpleNamespace(mime_type="audio/mpeg",title="Episode 10",name="a.mp3",duration=34,size=6789)
                    yield SimpleNamespace(file=file,document=True,message="",id=mid)
        job=dict(chat=self.chat,cursor=0,generation=1,ceiling=0)
        page=asyncio.run(history_reader.scan(Fixture(),SimpleNamespace(id=123,broadcast=True),job))
        self.assertEqual(page["ids"],[8,5000])
        self.assertTrue(page["done"])
        self.assertEqual(sync.metadata(page["posts"][0])["number"],10)
        with self.assertRaises(ValueError):
            asyncio.run(history_reader.scan(Fixture(),SimpleNamespace(id=123,broadcast=True,noforwards=True),job))
