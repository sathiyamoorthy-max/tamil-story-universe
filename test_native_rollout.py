"""Fresh candidate tests. Telegram and dealer responses are fixtures, codecs are real."""
from contextlib import closing
from pathlib import Path
import io
import json
import os
import sqlite3
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import business_controls as business
import dealers
import intake_ops
import media_controls as media
import native_delivery
import native_menu as menu
import native_office
import owner_media_intake
import payment_review
import provider_hub as hub
import store
import telegram_vault as vault
import video_library
import catalogue_adapters as adapter


class Rollout(unittest.TestCase):
    def setUp(self):
        self.tmp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,dict(OWNER_TELEGRAM_ID="10",PAYMENT_ADMIN_IDS="11",
            TELEGRAM_BOT_TOKEN="123456:fixture",TELEGRAM_VAULT_ENABLED="true",TELEGRAM_VAULT_CHAT_ID="-10020",
            TSU_RELEASE_MODE="bot-only",STORY_DB=str(self.tmp/"store.db"),STUDIO_ROOT=str(self.tmp/"studio"),
            LIVE_PAYMENTS_ENABLED="false"),clear=True))
        self.db=db=self.enterContext(closing(store.connect(os.environ["STORY_DB"])))
        store.init(db)
        self.sid=sid=media.create_series(db,10,"Original Test","original","studio-licence")
        media.license_series(db,10,sid,True)
        self.calls=[]
        media.set_route(db,10,sid,"","owner authority",self.call)
        for chat,label in zip(("-10011","-10012"),hub.INTERFACES):
            media.set_source(db,10,sid,chat,"Title","contract",True,self.call)
            native_office.apply(db,10,"register",f"{chat} | d{chat} | Publisher | {label} | 2020-01-01 | 2090-01-01")
            native_office.apply(db,10,"map",f"{chat} | {sid} | title | ta | original")
        self.calls.clear()

    def call(self,method,**kw):
        self.calls.append((method,kw))
        if method=="getMe":return {"id":123456}
        if method=="getChat":return {"id":int(kw["chat_id"]),"type":"channel"}
        if method=="getChatMember":return {"status":"administrator","can_post_messages":True}
        if method=="answerCallbackQuery":return True
        self.assertIn(method,{"sendAudio","sendVideo","copyMessage","sendMessage","editMessageText"})
        for row in kw.get("reply_markup",{}).get("inline_keyboard",[]):
            for b in row:
                self.assertNotIn("web_app",b)
                self.assertLessEqual(len(b.get("callback_data","").encode()),64)
        return {"chat":{"id":kw["chat_id"]},"message_id":len(self.calls),"text":kw.get("text","")}

    def test_catalogue_does_not_sell_empty_licensed_series(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location("catalogue_probe",Path(__file__).with_name("bot.py"))
        bot=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bot)
        bot.call=self.call
        bot.handle({"update_id":1,"message":{"from":{"id":12},"chat":{"id":12,"type":"private"},
                    "text":"/catalogue"}},self.db)
        self.assertNotIn("/buy",str(self.calls))
        self.assertNotIn("Original Test",str(self.calls))
        self.assertIn("தமிழ் Story Universe",str(self.calls))

    def test_walk_generated_home_panels_and_authority(self):
        for uid in (10,12):
            with self.subTest(uid=uid):
                menu.message(self.db,uid,uid,"/start",self.call)
                kb=self.calls[-2][1]["reply_markup"]
                self.assertEqual((kb["resize_keyboard"],kb["one_time_keyboard"],kb["is_persistent"]),(True,True,False))
                seen=set()
                pending=["home"]
                for row in kb["keyboard"]:
                    for button in row:
                        self.assertIn(button["text"],menu.KEYS)
                        pending.append(menu.KEYS[button["text"]])
                while pending:
                    code=pending.pop()
                    if code in seen or code.startswith("value:"):continue
                    if code.startswith("s:") and code!="s:"+self.sid and any(c.startswith("s:") and c!="s:"+self.sid for c in seen):continue
                    seen.add(code)
                    self.assertLess(len(seen),250)
                    self.calls.clear()
                    if code.startswith("ingest:"):
                        hub.pause(self.db,10,code.split(":")[1],False)
                    menu.action(self.db,uid,self.call,code)
                    if code!="noop":self.assertTrue(self.calls,code)
                    for method,data in self.calls:
                        markup=data.get("reply_markup",{})
                        self.assertNotIn("keyboard",markup)
                        for row in markup.get("inline_keyboard",[]):
                            for button in row:
                                payload=button.get("callback_data","")
                                if payload.startswith("nav:"):pending.append(payload[4:])
                if uid==10:
                    self.assertTrue({"integrations","providers:file-copy:0","providers:save-pro:0",
                        "reports","studio","health","marketing","sales","term","passes","payments","promotions"} <= seen)
                else:
                    self.assertFalse({"owner","payments","integrations","series:0"} & seen)
                    self.assertTrue({"browse","rewards","plan","account","notices","help","support","request"} <= seen)
        for code in ("integrations","providers:save-pro:0","pause:-10011:0","source:-10012:0","queue:0",
                     "sync","office:map","promotions","policy","settings","term","updates","customers:0","newscript"):
            with self.assertRaises(ValueError,msg=code):menu.action(self.db,12,self.call,code)
        for op in ("term","expense","giftcode","alias","newscript","profile","policy","reconcile"):
            with self.assertRaises(ValueError,msg=op):
                menu.input_value(self.db,12,self.call,dict(action=op,story_id=self.sid),"invalid")

    def post(self,chat,number,fmt="audio"):
        return dict(chat={"id":int(chat),"type":"channel"},message_id=number,caption=f"Title Ep {number}",
                    **{fmt:{"file_id":"LOCAL_"+fmt,"file_unique_id":"file_"+fmt,"file_size":500}})

    def snapshot(self,chat,kind):
        native_office.apply(self.db,10,"snapshot",chat+" | 1 | CONFIRM REPLACE\ntitle | ta | original | "+kind+" | regular | 90 | complete | 1-3")

    def test_real_codecs_owner_export_channel_copy_and_customer_scopes(self):
        db=self.db
        for kind,chat in (("audio","-10011"),("video","-10012")):
            self.snapshot(chat,kind)
            message=self.post(chat,1,kind)
            path=self.tmp/("episode.mp3" if kind=="audio" else "episode.mp4")
            fmt=["-i","sine=frequency=440","-codec:a","libmp3lame"] if kind=="audio" else [
                "-i","color=red:s=96x96:r=10","-c:v","libx264","-threads","1","-pix_fmt","yuv420p"]
            subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi",*fmt,"-t","0.5",str(path)],check=True)
            if kind=="audio":
                self.assertTrue(vault.enqueue(db,message))
                self.assertTrue(vault.enqueue(db,message))
            else:
                hub.start(db,10,chat,self.sid,self.call)
                message.update(chat={"id":10,"type":"private"},caption="Episode 1",**{"from":{"id":10}})
                owner_media_intake.handle(db,10,message,self.call)
            row=db.execute("SELECT * FROM telegram_inbox WHERE file_id=?",("LOCAL_"+kind,)).fetchone()
            hub.pause(db,10,chat,True)
            with self.assertRaises(dealers.Waiting) as err:vault.resolve_import(db,row)
            intake_ops.failure(db,row,err.exception)
            hub.pause(db,10,chat,False)
            dealers.tick(db)
            self.assertEqual(db.execute("SELECT state FROM telegram_inbox WHERE file_id=?",(row["file_id"],)).fetchone()[0],"queued")
            process=vault.process if kind=="audio" else video_library.ingest
            process(db,row,self.call,lambda _:path.read_bytes())
            process(db,row,self.call,lambda _:self.fail("duplicate download"))
            self.assertEqual(db.execute("SELECT chat FROM dealer_receipts WHERE kind=?",(kind,)).fetchone()[0],chat)
        self.assertEqual(len([m for m,_ in self.calls if m=="copyMessage"]),2)
        with closing(store.connect(os.environ["STORY_DB"])) as db:
            store.init(db)
            for fmt in ("a","v"):
                with self.assertRaises(ValueError):native_delivery.deliver(db,12,self.sid,fmt,1,"before",self.call)
                ref="grant"+fmt
                native_office.apply(db,10,"grant",f"{ref} | 12 | {self.sid} | {native_delivery.FORMATS[fmt]} | 1 | CONFIRM GIFT")
                with self.assertRaises(ValueError):native_delivery.deliver(db,12,self.sid,"a" if fmt=="v" else "v",1,"wrong",self.call)
                for _ in range(2):native_delivery.deliver(db,12,self.sid,fmt,1,"deliver"+fmt,self.call)
                native_office.apply(db,10,"revoke",ref+" | CONFIRM REVOKE")
                with self.assertRaises(ValueError):native_delivery.deliver(db,12,self.sid,fmt,1,"after",self.call)
        sends=[(m,d) for m,d in self.calls if m in ("sendAudio","sendVideo")]
        self.assertEqual([m for m,d in sends],["sendAudio","sendVideo"])
        self.assertTrue(all(d["protect_content"] and d["chat_id"]==12 for m,d in sends))

    def test_source_boundary_and_stale_selection(self):
        m=self.post("-10011",1)
        m.update(chat={"type":"private","id":10},caption="Episode 1",**{"from":{"id":10}})
        for bad in (dict(m,has_protected_content=True),dict(m,forward_origin={"chat":{"id":-10012}})):
            with self.assertRaises(ValueError):owner_media_intake.queue(self.db,10,self.sid,bad,source="-10011")
        with self.assertRaises(ValueError):hub.pause(self.db,12,"-10011",True)
        with self.assertRaises(ValueError):hub.start(self.db,12,"-10011",self.sid,self.call)
        hub.start(self.db,10,"-10011",self.sid,self.call)
        with self.db:self.db.execute("UPDATE native_menu_state SET expires=0")
        owner_media_intake.handle(self.db,10,m,self.call)
        self.assertFalse(self.db.execute("SELECT 1 FROM telegram_inbox").fetchone())

    def test_hash_verified_repair_and_unmatched_replacement(self):
        import hashlib
        from unittest.mock import Mock
        data=b"authorized-archive"
        digest=hashlib.sha256(data).hexdigest()
        db=self.db
        with db:
            db.execute("INSERT INTO episodes VALUES(?,1,?,?)",(self.sid,digest,"telegram:"+digest))
            db.execute("INSERT INTO telegram_audio VALUES(?,1,'OLD','x','-10020',70)",(self.sid,))
        with patch.dict(os.environ,TELEGRAM_VAULT_SOURCES_JSON=json.dumps({"-10020":{
                "aliases":{"Title":self.sid},"rights_reference":"own"}})):
            for mid,body,expected in [(71,b"wrong","OLD"),(72,data,"LOCAL_audio")]:
                m=self.post("-10020",1)
                m["message_id"]=mid
                self.assertTrue(vault.enqueue(db,m))
                hub.submit(db,10,self.call,"repair","",f"{self.sid} | audio | 1 | {mid}")
                hub.repair_next(db,self.call,Mock(return_value=body))
                self.assertEqual(db.execute("SELECT file_id FROM telegram_audio").fetchone()[0],expected)
        self.assertEqual([r[0] for r in db.execute("SELECT state FROM reference_repairs ORDER BY mid")],["held","verified"])

    def test_terms_snapshot_and_daily_bonus(self):
        db=self.db
        with db:
            db.execute("INSERT INTO episodes VALUES(?,1,'audio','telegram:audio')",(self.sid,))
            db.execute("UPDATE story_controls SET sales=1 WHERE story_id=?",(self.sid,))
        payment_review.set_package(db,10,self.sid,"monthly",100,50)
        menu.input_value(db,10,self.call,dict(action="bonus",story_id=""),"first | 10")
        old,_,days=payment_review.create(db,12,self.sid,"monthly")
        self.assertEqual(days,30)
        with self.assertRaises(ValueError):business.set_monthly(db,12,31)
        business.set_monthly(db,10,31)
        new,_,days=payment_review.create(db,13,self.sid,"monthly")
        self.assertEqual(days,31)
        for uid,order,term in [(12,old,30),(13,new,31)]:
            payment_review.record(db,uid,dict(currency="XTR",invoice_payload=order,total_amount=50,telegram_payment_charge_id="fixture"+order))
            payment_review.approve(db,11,order)
            t=int(time.time())
            payment_review.approve(db,10,order,now=t)
            self.assertTrue(store.allowed(db,uid,self.sid,t+term*86400-1))
            self.assertFalse(store.allowed(db,uid,self.sid,t+term*86400))
        import rewards
        self.assertEqual(rewards.balance(db,12),10)
        store.refund(db,"fixture"+old,12)
        self.assertEqual(rewards.balance(db,12),0)
        for _ in range(2):menu.action(db,12,self.call,"daily")
        self.assertEqual(db.execute("SELECT SUM(points) FROM checkins").fetchone()[0],5)
        menu.action(db,10,self.call,"reports")
        self.assertIn("net Stars",self.calls[-1][1]["text"])

    def test_signed_export_to_scheduled_worker_and_replay(self):
        root=self.tmp
        for p in ("incoming","prepared"):(root/p).mkdir(mode=0o700)
        now=int(time.time())
        cfg=dict(owner_uid=os.getuid(),sources={})
        keys={}
        for i,(source,interface) in enumerate(zip(("-10011","-10012"),hub.INTERFACES)):
            policy=dict(interface=interface,authorized=True,rights_reference="contract",valid_from=now-10,expires=now+86400,
                        titles={"title":["ta","original"]},input_key=str(i+1)*64,worker_key=str(i+3)*64)
            cfg["sources"][source]=policy
            keys[source]=policy["worker_key"]
            doc=dict(source=source,interface=interface,rights_reference="contract",authorized=True,protected=False,
                     created=now,sequence=2,items=[dict(provider_id="title",language="ta",edition="original",kind="audio",
                     quality=90,release="regular",complete=True,episodes=("101-105" if not i else "103-110"))])
            doc["signature"]=adapter.signature(doc,policy["input_key"])
            adapter.write(root/"incoming"/(source+".json"),json.dumps(doc).encode())
        adapter.write(root/"owner.json",json.dumps(cfg).encode())
        self.assertEqual(adapter.prepare(root)["prepared"],2)
        self.assertEqual(adapter.prepare(root)["unchanged"],2)
        with self.db:self.db.executemany("INSERT INTO episodes VALUES(?,?,?,?)",
            [(self.sid,n,str(n),"sample") for n in range(1,105) if n!=102])
        with patch.dict(os.environ,DEALER_SYNC_ENABLED="true",DEALER_KEYS_JSON=json.dumps(keys),DEALER_ROOT=str(root/"prepared")):
            dealers.tick(self.db)
            dealers.tick(self.db)
        report=dealers.compare(self.db,10,self.sid,"audio",1,110)
        self.assertEqual(report["missing"],[102,105,106,107,108,109,110])
        self.assertEqual(self.db.execute("SELECT gaps FROM dealer_scans").fetchone()[0],7)
        for change in (dict(protected=True),dict(sequence=1),dict(authorized=False),dict(interface="unknown")):
            bad=dict(doc,**change)
            bad["signature"]=adapter.signature(bad,policy["input_key"])
            adapter.write(root/"incoming"/(source+".json"),json.dumps(bad).encode())
            self.assertEqual(adapter.prepare(root)["held"],1)
        self.assertEqual(adapter.load(root/"prepared"/(source+".json"))["sequence"],2)
