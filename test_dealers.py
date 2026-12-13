"""No external calls. All sources, permissions and identifiers are fixtures."""
import hashlib
import hmac
import json
import os
from contextlib import closing
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch,Mock

import dealers
import media_passes
import store
import telegram_vault as vault
from source_trust import canonical


def signed(doc,key):
    return dict(doc,signature=hmac.new(key.encode(),canonical(doc),hashlib.sha256).hexdigest())


class DealerTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.enterContext(closing(store.connect(self.root/"library.db")))
        db = self.db
        store.init(db)
        self.sid, self.other = [r[0] for r in db.execute("SELECT id FROM stories LIMIT 2")]
        now = self.now = int(time.time())
        self.chats = ["-10011","-10012","-10013"]
        sources={chat:dict(rights_reference="licensed",aliases={"கதை":self.sid,"Moon":self.other}) for chat in self.chats}
        self.enterContext(patch.dict(os.environ,OWNER_TELEGRAM_ID="10",PAYMENT_ADMIN_IDS="11",
              TELEGRAM_VAULT_ENABLED="true",TELEGRAM_VAULT_CHAT_ID="-10020",
              TELEGRAM_VAULT_SOURCES_JSON=json.dumps(sources)))
        with db:
            db.execute("UPDATE stories SET licensed=1 WHERE id IN (?,?)",(self.sid,self.other))
        for chat,dealer in zip(self.chats,("A","B","A")):
            dealers.register(db,10,dict(chat=chat,dealer=dealer,name=dealer,interface="channel",
                   valid_from=now-100,expires=now+86400))
            dealers.mapping(db,10,dict(chat=chat,sid=self.sid,provider_id="serial",language="ta",edition="full"))

    def item(self,episodes,**overrides):
        return {**dict(provider_id="serial",language="ta",edition="full",kind="audio",
                release="regular",episodes=episodes,complete=True,quality=70),**overrides}

    def snapshot(self,i,items,seq=1):
        return dict(source=self.chats[i],created=self.now,sequence=seq,authorized=True,protected=False,items=list(items))

    def publish(self,i,*items,seq=1):
        return dealers.publish(self.db,self.chats[i],self.snapshot(i,items,seq),actor=10)

    def sets(self,kind="audio"):
        return dealers.compare(self.db,10,self.sid,kind,1,110)

    def test_union_not_maximum_and_no_embedded_gaps_lost(self):
        with self.db:
            self.db.executemany("INSERT INTO episodes VALUES(?,?,?,?)",
                 ((self.sid,n,str(n),"fixture") for n in range(1,105)))
        self.publish(0,self.item("101-105"))
        self.publish(1,self.item("103-110",quality=95))
        self.assertEqual(self.sets()["missing"],list(range(105,111)))
        self.assertEqual(self.sets()["selected"][105],self.chats[1])
        with self.db:
            self.db.execute("DELETE FROM episodes WHERE number IN (99,102)")
        result=self.sets()
        self.assertIn(102,result["missing"])
        self.assertIn(99,result["unavailable"])
        self.assertNotIn(103,result["missing"])

    def test_formats_release_priorities_and_incomplete(self):
        self.publish(0,self.item("5-7,10"),self.item("1,3",kind="video",release="advance"))
        self.publish(1,self.item("6",quality=71),self.item("8",complete=False))
        self.assertEqual(self.sets()["selected"][6],self.chats[1])
        self.assertEqual(self.sets()["incomplete"],[8])
        self.assertEqual(self.sets("video")["advance"],[1,3])
        self.assertEqual(self.sets("video")["regular"],[])
        with self.assertRaises(ValueError):dealers.check(self.db,self.chats[0],self.sid,"video",1)
        media_passes.window(self.db,10,dict(sid=self.sid,kind="video",number=1,opens=self.now+100))
        dealers.check(self.db,self.chats[0],self.sid,"video",1)
        self.publish(1,self.item("5",release="advance"),seq=2)
        self.assertEqual(self.sets()["release_review"],[5])

    def test_content_conflicts_never_replace(self):
        self.publish(0,self.item("2-3",sha256={"2":"a"*64,"3":"b"*64}))
        self.publish(1,self.item("2",sha256={"2":"c"*64}))
        with self.db:self.db.execute("INSERT INTO episodes VALUES(?,3,?,'original')",(self.sid,"d"*64))
        self.assertEqual(self.sets()["conflict"],[2,3])
        with self.assertRaises(ValueError):
            dealers.check(self.db,self.chats[0],self.sid,"audio",2)
        self.assertEqual(self.db.execute("SELECT path FROM episodes").fetchone()[0],"original")

    def test_multiple_stories_and_atomic_edition_failure(self):
        dealers.mapping(self.db,10,dict(chat=self.chats[0],sid=self.other,provider_id="moon",language="en",edition="print"))
        self.publish(0,self.item("1"),self.item("2",provider_id="moon",language="en",edition="print"))
        for bad in [dict(edition="other"),dict(language="en"),dict(provider_id="unknown")]:
            with self.assertRaises(ValueError):self.publish(0,self.item("9"),self.item("7",**bad),seq=2)
        self.assertEqual(self.sets()["missing"],[1])
        self.assertEqual(dealers.compare(self.db,10,self.other,"audio",1,2)["missing"],[2])
        with self.assertRaises(ValueError):
            dealers.mapping(self.db,10,dict(chat=self.chats[1],sid=self.sid,provider_id="x",language="en",edition="full"))

    def test_rotation_expiry_checkpoints_and_owner_notices(self):
        self.publish(0,self.item("1,3"),seq=8)
        self.publish(2,self.item("2,4"))
        self.publish(1,self.item("5"))
        with self.db:
            self.db.execute("UPDATE dealer_sources SET expires=? WHERE chat=?",(self.now-1,self.chats[0]))
            self.db.execute("INSERT INTO grants VALUES(99,?,NULL,'paid',0)",(self.sid,))
            self.db.execute("INSERT INTO episodes VALUES(?,1,'x','kept')",(self.sid,))
        self.assertEqual(self.sets()["missing"],[2,4,5])
        dealers.tick(self.db)
        dealers.tick(self.db)
        dealers.change(self.db,10,self.chats[2],"revoked")
        self.assertEqual(self.sets()["missing"],[5])
        self.assertEqual(self.sets()["stored"],[1])
        self.assertTrue(store.allowed(self.db,99,self.sid))
        self.assertEqual(dict(self.db.execute("SELECT chat,checkpoint FROM dealer_sources"))[self.chats[0]],8)
        with self.assertRaises(ValueError):dealers.change(self.db,10,self.chats[2],"active")
        call=Mock()
        with patch.dict(os.environ,INTEGRATION_ALERTS_ENABLED="true"):
            dealers.notify(self.db,call)
            dealers.notify(self.db,call)
        call.assert_called_once()
        self.assertEqual(call.call_args.kwargs["chat_id"],10)

    def test_signed_drop_bad_key_isolated_and_replay_rejected(self):
        keys = dict(zip(self.chats,("a"*40,"b"*40,"c"*40)))
        for i,chat in enumerate(self.chats):
            doc=signed(self.snapshot(i,[self.item(str(i+1))]),keys[chat] if i else "x"*40)
            (self.root/(chat+".json")).write_text(json.dumps(doc))
        with patch.dict(os.environ,DEALER_SYNC_ENABLED="true",DEALER_ROOT=str(self.root),DEALER_KEYS_JSON=json.dumps(keys)):
            dealers.tick(self.db)
        self.assertEqual(self.sets()["missing"],[2,3])
        with self.assertRaises(ValueError):dealers.active(self.db,self.chats[0])
        with self.assertRaises(ValueError):dealers.publish(self.db,self.chats[2],doc,key=keys[self.chats[2]])
        with self.assertRaises(ValueError):dealers.publish(self.db,self.chats[1],doc,key=keys[self.chats[2]])
        with self.assertRaises(ValueError):self.publish(1,self.item("4-6"),self.item("6"),seq=2)

    def test_owner_and_limits(self):
        for func,args in [(dealers.dashboard,()),(dealers.compare,(self.sid,"audio",1,10)),
                          (dealers.register,({},)),(dealers.mapping,({},)),(dealers.change,(self.chats[0],"paused"))]:
            with self.assertRaises(ValueError):func(self.db,11,*args)
        for spec in ("0","4-3","1-999999","1-2,2","-5","5.3","1,,2"):
            with self.assertRaises(ValueError):dealers.expand(spec)
        self.assertEqual(len(dealers.expand("1-1001")),1001)
        with self.assertRaises(ValueError):dealers.compare(self.db,10,self.sid,"audio",1,1001)

    def queued(self,i=0):
        msg={"chat":{"id":int(self.chats[i])},"message_id":19,"caption":"கதை episode 2",
             "audio":{"file_id":"a","file_unique_id":"uid","file_size":3}}
        self.assertTrue(vault.enqueue(self.db,msg))
        return self.db.execute("SELECT * FROM telegram_inbox WHERE chat=?",(self.chats[i],)).fetchone()

    def test_rights_rechecked_before_copy_and_after_transfer(self):
        self.publish(0,self.item("2"))
        row=self.queued()
        call=Mock()
        def revoke(_):
            dealers.change(self.db,10,self.chats[0],"paused")
            return b"abc"
        with self.assertRaises(ValueError):vault.process(self.db,row,call,revoke,lambda _:("e"*64,"f"*64))
        call.assert_not_called()
        dealers.change(self.db,10,self.chats[0],"active")
        def sent(*a,**kw):
            dealers.change(self.db,10,self.chats[0],"revoked")
            return {"message_id":11}
        with self.assertRaises(ValueError):vault.process(self.db,row,sent,lambda _:b"abc",lambda _:("e"*64,"f"*64))
        self.assertEqual(self.db.execute("SELECT state FROM telegram_inbox").fetchone()[0],"copying")
        self.assertFalse(self.db.execute("SELECT 1 FROM episodes").fetchone())

    def test_selected_source_only_checksum_and_duplicate(self):
        self.publish(0,self.item("2",quality=20))
        self.publish(1,self.item("2",sha256={"2":"a"*64}))
        call=Mock(return_value={"message_id":50})
        download=Mock(return_value=b"abc")
        with self.assertRaises(ValueError):vault.process(self.db,self.queued(),call,download)
        download.assert_not_called()
        row=self.queued(1)
        with self.assertRaises(ValueError):vault.process(self.db,row,call,download,lambda _:("b"*64,"x"*64))
        call.assert_not_called()
        vault.process(self.db,row,call,download,lambda _:("a"*64,"x"*64))
        self.assertEqual(self.db.execute("SELECT chat FROM dealer_receipts").fetchone()[0],self.chats[1])
        self.assertEqual(self.sets()["missing"],[])
        vault.process(self.db,row,call,download)
        call.assert_called_once()

    def test_pre_download_fallback_after_pause_and_restart(self):
        self.publish(0,self.item("2",quality=40))
        self.publish(1,self.item("2",quality=90))
        self.queued()
        with patch("telegram_vault.api") as call:
            vault.tick(self.db)
            call.assert_not_called()
        self.assertEqual(self.db.execute("SELECT state FROM telegram_inbox").fetchone()[0],"paused")
        with closing(store.connect(self.root/"library.db")) as db:
            store.init(db)
            dealers.change(db,10,self.chats[1],"paused")
            dealers.tick(db)
            self.assertEqual(db.execute("SELECT state FROM telegram_inbox").fetchone()[0],"queued")
            self.assertFalse(db.execute("SELECT 1 FROM dealer_waiting").fetchone())

    def test_cancelled_wait_never_reopens(self):
        from intake_ops import cancel
        self.queued()
        vault.tick(self.db)
        cancel(self.db,10,self.chats[0],19)
        self.publish(0,self.item("2"))
        dealers.tick(self.db)
        self.assertEqual(self.db.execute("SELECT state FROM telegram_inbox").fetchone()[0],"cancelled")

    def test_story_license_and_alias_removed(self):
        self.publish(1,self.item("3"))
        with self.db:self.db.execute("UPDATE stories SET licensed=0 WHERE id=?",(self.sid,))
        self.assertEqual(self.sets()["missing"],[])
        with self.db:
            self.db.execute("UPDATE stories SET licensed=1 WHERE id=?",(self.sid,))
            self.db.execute("INSERT INTO managed_publisher_sources VALUES(?,'changed','{}',0)",(self.chats[1],))
        self.assertEqual(self.sets()["missing"],[])
