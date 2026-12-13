import json, os, subprocess, tempfile, time, unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from flask import Flask
import delivery, gateway, media_controls, telegram_vault
from store import init, connect

class LargeMedia(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,dict(LOCAL_BOT_API_URL="http://telegram-bot-api:8081",
            LOCAL_BOT_MEDIA_ROOT=str(self.root),TELEGRAM_VAULT_ENABLED="true",
            TELEGRAM_VAULT_CHAT_ID="-1000",OWNER_TELEGRAM_ID="10")))
        (self.root/"documents").mkdir()
        self.file=self.root/"documents"/"input.mp3"

    def test_ranges_and_integrity(self):
        with self.file.open("wb") as f:
            f.seek(24*1024*1024)
            f.write(b"tail")
        info={"file_path":str(self.file),"file_size":self.file.stat().st_size}
        data=telegram_vault.fetch_audio("id",lambda *a,**kw:info)
        sha=gateway.digest(data)
        server=Flask(__name__)
        @server.get("/")
        def get():
            return gateway.response(gateway.verified(data,sha),"audio/mpeg","episode.mp3")
        with server.test_client() as client:
            with client.get("/",headers={"Range":"bytes=-4"}) as r:
                self.assertEqual((r.status_code,r.data),(206,b"tail"))
                self.assertNotIn(str(self.file),str(r.headers))
            self.assertEqual(client.get("/",headers={"Range":"bytes=99999999-"}).status_code,416)
        self.file.write_bytes(b"changed")
        with self.assertRaises(ValueError):gateway.verified(data,sha)
        link=self.file.with_name("outside")
        link.symlink_to(self.file)
        with self.assertRaises(ValueError):gateway.local_file({"file_path":str(link)})
        with patch.dict(os.environ,LOCAL_BOT_API_URL="http://example.org:80"):
            with self.assertRaises(ValueError):gateway.limit()

    def test_signed_delivery_to_catalogue(self):
        db=self.enterContext(closing(connect(self.root/"db")))
        init(db)
        sid=media_controls.create_series(db,10,"காற்று","original","right")
        media_controls.license_series(db,10,sid,True)
        with db:
            db.execute("INSERT INTO managed_vault_routes VALUES(?,'-1002','owner')",(sid,))
            db.execute("INSERT INTO managed_publisher_sources VALUES('-1001','right',?,1)",(json.dumps({"காற்று":sid}),))
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=500:duration=1",str(self.file)],check=True)
        key="z"*40
        delivery.export(self.root,"-1001","காற்று",3,[self.file],key,"licensed")
        manifest=next((self.root/"-1001").glob("*.json"))
        sent=[]
        def call(method,**kw):
            if method=="getMe":return {"id":8}
            if method=="getChat":return {"type":"channel","id":-1002}
            if method=="getChatMember":return {"status":"administrator","can_post_messages":True}
            self.assertEqual(method,"sendDocument")
            sent.append(kw)
            return {"chat":{"id":-1002},"message_id":21,"caption":kw["caption"],"has_protected_content":True,
                    "document":{"file_id":"id","file_unique_id":"unique","file_name":"x.mp3"}}
        now=int(time.time())
        with self.assertRaises(ValueError):delivery.deliver(db,manifest,"a"*40,call,now)
        self.assertTrue(delivery.deliver(db,manifest,key,call,now))
        self.assertFalse(delivery.deliver(db,manifest,key,call,now))
        self.assertEqual(len(sent),1)
        row=db.execute("SELECT * FROM telegram_inbox").fetchone()
        telegram_vault.process(db,row,call,lambda f:self.file)
        self.assertEqual(db.execute("SELECT state FROM deliveries").fetchone()[0],"stored")
        self.assertEqual(db.execute("SELECT number FROM episodes").fetchone()[0],3)
