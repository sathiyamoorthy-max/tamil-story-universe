"""Synthetic owner responses for control logic. These tests never create a live receipt."""
from contextlib import closing
import importlib.util
from pathlib import Path
import io
import os
import tarfile
import time
import unittest
from unittest.mock import Mock, patch

import store
import media_controls
import release_services
from ops import release as r, window as w

OWNER=111111
ENV=dict(TELEGRAM_BOT_TOKEN="123456:"+"test"*9,OWNER_TELEGRAM_ID=str(OWNER),APP_SECRET="a"*35,
         STORY_DB="/data/store.db",MEDIA_ROOT="/data/media",TSU_RELEASE_MODE="bot-only",
         TELEGRAM_VAULT_ENABLED="true",TELEGRAM_VAULT_CHAT_ID="-1002")


def message(text):
    return {"update_id":724,"message":{"from":{"id":OWNER},"chat":{"id":OWNER,"type":"private"},"text":text}}


class NativeGate(unittest.TestCase):
    def test_explicit_profile_preserves_web_guard(self):
        r.check_env(ENV,"bot-only")
        for mode in ("web","native",""):
            with self.assertRaises(r.Hold):r.check_env(ENV,mode)
        for key,value in (("TELEGRAM_VAULT_CHAT_ID","bad"),("LIVE_PAYMENTS_ENABLED","true"),
                          ("TELEGRAM_BOT_TOKEN","wrong"),("OWNER_TELEGRAM_ID",""),
                          ("STORY_DB","/tmp/other.db"),("LOCAL_BOT_API_URL","http://localhost:8081")):
            with self.assertRaises(r.Hold):r.check_env(dict(ENV,**{key:value}),"bot-only")

    def test_evidence_cannot_cross_profiles(self):
        spec=dict(profile="bot-only",target=r.TARGET)
        receipt=dict(session="test",completed=50,release=spec,events=[*r.OBSERVATIONS["bot-only"],"restored"])
        approval=dict(session="test",release=spec,time=51,offsite=True,drained=True)
        r.check_evidence(receipt,approval,spec,55)
        for name in receipt["events"]:
            partial=dict(receipt,events=[e for e in receipt["events"] if e!=name])
            with self.assertRaises(r.Hold):r.check_evidence(partial,approval,spec,55)
        for mode in ("web","untrusted"):
            other=dict(spec,profile=mode)
            with self.assertRaises(r.Hold):
                r.check_evidence(dict(receipt,release=other),dict(approval,release=other),other,55)

    def test_only_git_blobs_and_no_compilation(self):
        a=r.Release(Path.cwd(),Path.cwd(),profile="bot-only")
        before,after=a.manifest(r.BASE),a.manifest(r.TARGET)
        with tarfile.open(fileobj=io.BytesIO(a.overlay())) as tar:
            self.assertEqual(set(tar.getnames()),{"Dockerfile"}|{n for n in after if before.get(n)!=after[n]})
            dockerfile=tar.extractfile("Dockerfile").read().decode()
            self.assertIn("FROM tsu-candidate:357db3b",dockerfile)
            self.assertNotIn("RUN ",dockerfile)
            for name in tar.getnames()[1:]:
                self.assertEqual(tar.extractfile(name).read(),Path(name).read_bytes())

    def test_existing_candidate_is_revalidated_without_build(self):
        a=r.Release(Path.cwd(),Path.cwd(),profile="bot-only")
        a.verify_image=Mock(return_value={"Id":"candidate"})
        with patch.object(r,"docker",return_value="candidate") as docker:
            self.assertEqual(a.candidate(True),"candidate")
            docker.assert_called_once()
        a.verify_image.assert_called_once_with("tsu-candidate:"+r.TARGET[:7],r.TARGET)
        with patch.object(r,"docker",return_value=""):
            with self.assertRaises(r.Hold):a.candidate(False)

    def test_never_ack_other_users_transactions_or_writes(self):
        for update in [message("/approve x"),message("/finish"),message("/myplan"),
                       {"update_id":4,"pre_checkout_query":{}},{"update_id":9,"channel_post":{}}]:
            if update.get("message",{}).get("text")=="/finish":
                update["message"]["from"]["id"]=33
            if update.get("message",{}).get("text")=="/myplan":
                update["message"]["successful_payment"]={}
            bot=Mock()
            bot.call.return_value=[update]
            with self.assertRaises(RuntimeError):
                w.native_checks(bot,None,OWNER,time.monotonic()+5)
            bot.call.assert_called_once_with("getUpdates",limit=1,timeout=5)
            bot.handle.assert_not_called()

    def test_real_routes_require_matching_api_responses(self):
        with patch.dict(os.environ,ENV,clear=True),closing(store.connect(":memory:")) as db:
            store.init(db)
            spec=importlib.util.spec_from_file_location("test_native_poll",Path("bot.py"))
            bot=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(bot)
            def reply(method,**data):
                if method=="answerCallbackQuery":return True
                return {"message_id":31,"chat":{"id":data["chat_id"]},"text":data.get("text",""),
                        "has_protected_content":data.get("protect_content")}
            bot.call=reply
            marked=set()
            w.owner_reply(bot,OWNER,message("/start test"),db)
            self.assertEqual(w.native_step(bot,db,OWNER,message("/finish"),marked),set())
            self.assertEqual(w.native_step(bot,db,OWNER,message("📚 Stories"),marked),{"native-stories"})
            for command in w.NATIVE_COMMANDS:
                marked.update(w.native_step(bot,db,OWNER,message(command),marked))
            marked.update(w.native_step(bot,db,OWNER,message("/finish"),marked))
            self.assertEqual(marked|{"owner-reply"},r.OBSERVATIONS["bot-only"])
            sid=media_controls.create_series(db,OWNER,"Demo","original","fixture")
            media_controls.license_series(db,OWNER,sid,True)
            with db:
                db.execute("INSERT INTO episodes VALUES(?,1,'sha','telegram:sha')",(sid,))
                db.execute("INSERT INTO telegram_audio VALUES(?,1,'fixture','unique','-1002',4)",(sid,))
            q={"update_id":19,"callback_query":{"id":"test","from":{"id":OWNER},"data":f"ep:a:{sid}:1",
                "message":{"chat":{"id":OWNER,"type":"private"}}}}
            self.assertEqual(w.native_step(bot,db,OWNER,q,marked),set())
            release_services.set_preview(db,OWNER,sid,"audio",1,True)
            q["callback_query"]["id"]="second"
            self.assertEqual(w.native_step(bot,db,OWNER,q,marked),{"protected-media"})
            bot.call=lambda m,**kw:{"message_id":5,"chat":{"id":OWNER},"text":"Request failed."}
            with self.assertRaises(RuntimeError):w.native_step(bot,db,OWNER,message("/dealers"),marked)
