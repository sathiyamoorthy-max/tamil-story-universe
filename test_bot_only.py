"""Offline native subscription, delivery, dealer and authorization tests."""
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

import chat_library
import dealers
import media_controls as media
import media_passes
import native_delivery
import native_menu
import native_office
import owner_controls
import owner_media_intake
import release_services
import store
import telegram_vault
from miniapp_mode import bot_only, miniapp_url


def load(name):
    spec = importlib.util.spec_from_file_location("fixture_"+name,Path(__file__).with_name(name+".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BotOnly(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ,dict(TSU_RELEASE_MODE="bot-only",TELEGRAM_BOT_TOKEN="123456:fixture",
             APP_SECRET="x"*40,OWNER_TELEGRAM_ID="10",TELEGRAM_VAULT_ENABLED="true",
             TELEGRAM_VAULT_CHAT_ID="-10020",LIVE_PAYMENTS_ENABLED="false"),clear=True))
        self.db = db = self.enterContext(closing(store.connect(":memory:")))
        store.init(db)
        self.sid = sid = media.create_series(db,10,"தமிழ்க் கதை","original","rights")
        media.license_series(db,10,sid,True)
        with db:
            db.execute("INSERT INTO episodes VALUES(?,1,'audio','telegram:audio')",(sid,))
            db.execute("INSERT INTO telegram_audio VALUES(?,1,'AUDIO_A','uA','-10020',10)",(sid,))
            db.execute("INSERT INTO video_assets VALUES(?,1,'video','VIDEO_V','uV','-10020',11)",(sid,))
        self.calls=[]
        self.bot=load("bot")
        self.bot.call=self.call

    def call(self,method,**kw):
        self.calls.append((method,kw))
        if method=="getMe":return {"id":123456}
        if method=="getChat":return {"id":int(kw["chat_id"]),"type":"channel"}
        if method=="getChatMember":return {"status":"administrator","can_post_messages":True}
        if method=="answerCallbackQuery":return True
        for row in kw.get("reply_markup",{}).get("inline_keyboard",[]):
            for button in row:
                self.assertNotIn("web_app",button)
                self.assertLessEqual(len(button.get("callback_data","").encode()),64)
        return {"message_id":len(self.calls),"chat":{"id":kw.get("chat_id")},"text":kw.get("text")}

    def text(self,body,uid=12):
        self.bot.handle({"message":{"chat":{"id":uid,"type":"private"},"from":{"id":uid},"text":body}},self.db)

    def click(self,data,uid=12,qid=None,chat=None):
        self.bot.handle({"callback_query":{"from":{"id":uid},"id":qid or str(len(self.calls)+1),
                       "message":{"chat":{"id":chat or uid,"type":"private"}},"data":data}},self.db)

    def sent(self):
        return [(m,v) for m,v in self.calls if m in ("sendAudio","sendVideo","sendDocument","copyMessage")]

    def gift(self,kind="regular",uid=12,ref="gift"):
        native_office.apply(self.db,10,"grant",f"{ref} | {uid} | {self.sid} | {kind} | 2 | CONFIRM GIFT")

    def test_menu_picker_entitlement_replay_and_expiry(self):
        self.gift()
        self.text("/start")
        self.text("🎧 என் நூலகம்")
        self.click("story:"+self.sid)
        self.text("1-10")
        self.assertIn("eps:v:",str(self.calls[-1]))
        self.click("eps:a:"+self.sid+":1:10")
        data=self.calls[-1][1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        self.click(data,qid="single")
        self.click(data,qid="single")
        self.assertEqual(len(self.sent()),1)
        method,kw=self.sent()[0]
        self.assertEqual((method,kw["audio"],kw["chat_id"],kw["protect_content"]),("sendAudio","AUDIO_A",12,True))
        self.text("/myplan")
        self.assertIn("தமிழ்க் கதை",self.calls[-1][1]["text"])
        with self.db:self.db.execute("UPDATE grants SET expires=?",(int(time.time()),))
        self.click(data)
        self.assertEqual(len(self.sent()),1)
        self.text("/myplan")
        self.assertIn("No active",self.calls[-1][1]["text"])

    def test_video_scope_and_stolen_callback(self):
        self.gift("video")
        self.click(f"ep:a:{self.sid}:1")
        data=f"ep:v:{self.sid}:1"
        self.click(data,chat=13)
        self.click(data,uid=13)
        self.assertFalse(self.sent())
        self.click(data)
        self.assertEqual(self.sent()[0][1]["video"],"VIDEO_V")
        self.assertTrue(self.sent()[0][1]["protect_content"])
        native_office.apply(self.db,10,"revoke","gift | CONFIRM REVOKE")
        self.click(data)
        self.assertEqual(len(self.sent()),1)

    def test_block_hidden_deactivated_rights_or_storage(self):
        self.gift()
        sid=self.sid
        data=f"ep:a:{sid}:1"
        media.hide_episode(self.db,10,sid,"audio",1,True,"review")
        self.click(data)
        media.hide_episode(self.db,10,sid,"audio",1,False,"cleared")
        owner_controls.block(self.db,10,sid,12,True,"review")
        self.click(data)
        owner_controls.block(self.db,10,sid,12,False,"cleared")
        for key,value in [("TELEGRAM_VAULT_ENABLED","false"),("TELEGRAM_VAULT_CHAT_ID","-10099"),
                          ("TSU_RELEASE_MODE","optional")]:
            with patch.dict(os.environ,{key:value}):self.click(data)
        with self.db:self.db.execute("UPDATE telegram_audio SET file_id='https://untrusted.invalid/file'")
        self.click(data)
        with self.db:
            self.db.execute("UPDATE telegram_audio SET file_id='AUDIO_A'")
            self.db.execute("INSERT INTO telegram_inbox(chat,message,file_id,file_unique,protected) VALUES('10',1,'AUDIO_A','uA',1)")
        self.click(data)
        media.license_series(self.db,10,sid,False)
        self.click(f"ep:v:{sid}:1")
        self.assertFalse(self.sent())

    def test_preview_and_advance_window(self):
        data=f"ep:a:{self.sid}:1"
        self.click(data)
        self.assertFalse(self.sent())
        release_services.set_preview(self.db,10,self.sid,"audio",1,True)
        self.click(data)
        self.assertEqual(len(self.sent()),1)
        with self.db:self.db.execute("INSERT INTO advance_windows VALUES(?,'audio',1,?)",(self.sid,int(time.time())+900))
        self.gift()
        self.click(data)
        self.assertEqual(len(self.sent()),1)
        self.gift("advance",ref="early")
        self.click(data)
        self.assertEqual(len(self.sent()),2)

    def test_no_automatic_retry_after_unknown_send(self):
        self.gift()
        with self.assertRaises(ValueError):
            native_delivery.deliver(self.db,12,self.sid,"a",1,"unique",lambda *a,**k:1/0)
        self.click(f"ep:a:{self.sid}:1",qid="unique")
        self.assertFalse(self.sent())
        self.assertEqual(self.db.execute("SELECT state FROM native_requests").fetchone()[0],"uncertain")

    def test_legacy_all_and_combo(self):
        with self.db:self.db.execute("INSERT INTO grants VALUES(12,'*',NULL,'all',0)")
        self.click(f"ep:a:{self.sid}:1")
        with self.db:
            self.db.execute("UPDATE grants SET revoked=1")
            self.db.execute("INSERT INTO grants VALUES(12,'combo:test',NULL,'combo',0)")
            self.db.execute("INSERT INTO combo_grant_items VALUES('combo',?)",(self.sid,))
        self.click(f"ep:v:{self.sid}:1")
        self.assertEqual(len(self.sent()),2)

    def test_dealer_control_plane_and_inactive_rights(self):
        self.text("/dealers")
        self.assertIn("Owner only",str(self.calls[-1]))
        self.text("/dealers",10)
        self.assertIn("Dealer centre",str(self.calls[-1]))
        sid=self.sid
        media.set_source(self.db,10,sid,"-10019","Story","licensed",True,self.call)
        for op,value in [
            ("register","-10019 | d | Dealer | channel | 2020-01-01 | 2090-01-01"),
            ("map",f"-10019 | {sid} | id1 | ta | original"),
            ("snapshot","-10019 | 1 | CONFIRM REPLACE\nid1 | ta | original | audio | regular | 90 | complete | 1-3"),
            ("compare",f"{sid} | audio | 1 | 4")]:
            self.click("nav:office:"+op,10)
            self.text(value,10)
        self.assertIn("missing",str(self.calls[-1]))
        with self.db:self.db.execute("INSERT INTO dealer_receipts VALUES(?,'audio',1,'-10019',1,'audio')",(sid,))
        self.gift()
        self.click(f"ep:a:{sid}:1")
        self.assertEqual(len(self.sent()),1)
        native_office.apply(self.db,10,"change","-10019 | paused")
        self.click(f"ep:a:{sid}:1")
        self.assertEqual(len(self.sent()),1)
        with self.assertRaises(ValueError):native_office.apply(self.db,12,"change","-10019 | active")
        with self.assertRaises(ValueError):native_office.apply(self.db,10,"change","-10019 | revoked")

    def test_explicit_common_intake_and_private_destination(self):
        with self.assertRaises(ValueError):owner_media_intake.series_target(self.db,self.sid)
        media.set_route(self.db,10,self.sid,"","verified",self.call)
        m=dict(chat={"id":10,"type":"private"},message_id=9,audio={"file_id":"AA","file_unique_id":"BB"},
               caption="Episode 2",**{"from":{"id":10}})
        with self.assertRaises(ValueError):owner_media_intake.queue(self.db,10,self.sid,dict(m,has_protected_content=True))
        owner_media_intake.queue(self.db,10,self.sid,m)
        row=self.db.execute("SELECT * FROM telegram_inbox").fetchone()
        telegram_vault.process(self.db,row,self.call,lambda f:b"fixture",lambda f:("a"*64,"b"*64))
        self.assertEqual(self.sent()[-1][0],"copyMessage")
        self.gift()
        self.click(f"ep:a:{self.sid}:2")
        self.assertEqual(self.sent()[-1][1]["audio"],"AA")
        self.assertTrue(self.sent()[-1][1]["protect_content"])

    def test_owner_intake_toggle(self):
        self.click("nav:e:intake:"+self.sid,10)
        buttons=self.calls[-1][1]["reply_markup"]["inline_keyboard"]
        self.click(buttons[0][1]["callback_data"],10)
        self.assertTrue(self.db.execute("SELECT 1 FROM intake_pauses WHERE story_id=?",(self.sid,)).fetchone())

    def test_live_switch_cannot_enable_native_checkout(self):
        with patch.dict(os.environ,LIVE_PAYMENTS_ENABLED="true",MINIAPP_URL="https://example.invalid/"):
            self.assertIsNone(miniapp_url())
            self.assertFalse(owner_controls.payments_open(self.db,True))
            for t in ("/buy "+self.sid,"/package "+self.sid+" weekly","/all weekly","/subscribe","/combo offer"):
                self.text(t)
            self.click("offer:"+self.sid+":weekly:3")
            self.assertFalse(any(m in ("sendInvoice","createInvoiceLink") for m,_ in self.calls))
            self.assertFalse(self.db.execute("SELECT 1 FROM orders").fetchone())
        with self.assertRaises(ValueError):bot_only({"TSU_RELEASE_MODE":"typo"})

    def test_loopback_health_only_without_domain(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,STORY_DB=d+"/test.db",MEDIA_ROOT=d+"/media"):
            client=load("app").app.test_client()
            self.assertEqual(client.get("/health").status_code,200)
            self.assertEqual(client.get("/").status_code,404)
            self.assertEqual(client.post("/login",json={}).status_code,404)
            self.assertEqual(client.get("/api/stories").status_code,404)
