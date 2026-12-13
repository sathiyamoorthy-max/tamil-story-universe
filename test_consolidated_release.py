import hashlib
import importlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import struct
import sys
import tempfile
import threading
import unittest
import wave
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch
from zipfile import ZipFile

import intake_ops
from store import connect, init
import studio
from studio_documents import extract
from studio_jobs import artifact_hashes
from telegram_vault import enqueue, process
from video_library import media_probe


class VaultConcurrency(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / "store.db"
        self.db = self.enterContext(closing(connect(self.path)))
        init(self.db)
        self.sid = self.db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        with self.db:
            self.db.execute("UPDATE stories SET licensed=1 WHERE id=?", (self.sid,))
        self.enterContext(patch.dict(os.environ, {
            "OWNER_TELEGRAM_ID": "10", "TELEGRAM_VAULT_ENABLED": "true",
            "TELEGRAM_VAULT_CHAT_ID": "-1002", "TELEGRAM_STORY_CHANNELS_JSON": "{}",
            "TELEGRAM_VAULT_SOURCES_JSON": json.dumps({"-1001": {
                "rights_reference": "synthetic fixture", "aliases": {"Alpha": self.sid},
            }}),
        }))

    def add(self, number):
        enqueue(self.db, {"chat": {"id": -1001}, "message_id": number, "caption": "Alpha Ep 1",
                          "audio": {"file_id": f"file-{number}", "file_unique_id": f"unique-{number}"}})
        return self.db.execute("SELECT * FROM telegram_inbox WHERE message=?", (number,)).fetchone()

    def state(self, number):
        return self.db.execute("SELECT state FROM telegram_inbox WHERE message=?", (number,)).fetchone()[0]

    def test_distinct_workers_cannot_copy_same_episode(self):
        first, second = self.add(1), self.add(2)
        reserved = threading.Event()
        release = threading.Event()
        calls = []

        def copy(method, **fields):
            calls.append(fields["message_id"])
            reserved.set()
            self.assertTrue(release.wait(5))
            return {"message_id": 100}

        def work(row, call):
            with closing(connect(self.path)) as db:
                process(db, row, call, lambda _: b"fixture", lambda _: ("a" * 64, "b" * 64))

        with ThreadPoolExecutor(max_workers=2) as pool:
            underway = pool.submit(work, first, copy)
            try:
                self.assertTrue(reserved.wait(5))
                work(first, self.fail)
                with self.assertRaisesRegex(ValueError, "Conflicting active or uncertain"):
                    work(second, self.fail)
                self.assertEqual(self.state(1), "copying")
            finally:
                release.set()
            underway.result(timeout=5)
        self.assertEqual(calls, [1])
        self.assertEqual(self.state(1), "stored")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM intake_copy_reservations").fetchone()[0], 0)

    def test_uncertain_copy_holds_reservation_after_reopen(self):
        first, second = self.add(1), self.add(2)
        def unknown(*args, **kwargs):
            raise TimeoutError("synthetic Telegram timeout")
        with self.assertRaises(TimeoutError):
            process(self.db, first, unknown, lambda _: b"a", lambda _: ("a", "b"))
        with closing(connect(self.path)) as restarted:
            intake_ops.failure(restarted, first, TimeoutError())
            with self.assertRaises(ValueError):
                intake_ops.retry(restarted, 10, "-1001", 1)
            with self.assertRaises(ValueError):
                intake_ops.cancel(restarted, 10, "-1001", 1)
            process(restarted, first, self.fail, lambda _: b"a", lambda _: ("a", "b"))
            with self.assertRaisesRegex(ValueError, "Conflicting active or uncertain"):
                process(restarted, second, self.fail, lambda _: b"a", lambda _: ("c", "d"))
        self.assertEqual(self.state(1), "copying")

    def test_owner_cancellation_and_global_pause_win_before_copy(self):
        row = self.add(1)
        def download(_):
            with closing(connect(self.path)) as writer:
                intake_ops.set_global(writer, 10, False)
            return b"synthetic"
        process(self.db, row, self.fail, download, lambda _: ("a", "b"))
        self.assertEqual(self.state(1), "queued")
        with self.assertRaises(ValueError):
            intake_ops.cancel(self.db, 11, "-1001", 1)
        intake_ops.cancel(self.db, 10, "-1001", 1)
        intake_ops.set_global(self.db, 10, True)
        process(self.db, row, self.fail, self.fail)
        self.assertEqual(self.state(1), "cancelled")

    def test_uncertain_copy_can_use_independent_archive_evidence(self):
        from telegram_vault import reconcile_copy
        first=self.add(1)
        def interrupted(*args,**kwargs):
            raise TimeoutError()
        with self.assertRaises(TimeoutError):
            process(self.db,first,interrupted,lambda _: b"original",lambda _: ("hash","fingerprint"))
        with self.db:
            self.db.execute("UPDATE intake_copy_reservations SET started=0")
        sources=json.loads(os.environ["TELEGRAM_VAULT_SOURCES_JSON"])
        sources["-1002"]=sources["-1001"]
        with patch.dict(os.environ,{"TELEGRAM_VAULT_SOURCES_JSON":json.dumps(sources)}):
            enqueue(self.db,{"chat":{"id":-1002},"message_id":100,"caption":"Alpha Ep 1",
                             "audio":{"file_id":"archive-file","file_unique_id":"archive-unique"}})
            with self.assertRaisesRegex(ValueError,"checksums"):
                reconcile_copy(self.db,10,"-1001",1,100,lambda _:b"different",lambda *_:("bad","audio/mpeg","other"))
            self.assertEqual(self.state(1),"copying")
            reconcile_copy(self.db,10,"-1001",1,100,lambda _:b"original",
                           lambda *_:("hash","audio/mpeg","fingerprint"))
        self.assertEqual(self.state(1),"stored")
        self.assertEqual(self.state(100),"stored")
        self.assertEqual(tuple(self.db.execute("SELECT file_id,vault_message FROM telegram_audio").fetchone()),
                         ("archive-file",100))


SCRIPT = " ".join(["காற்றின் வழியில் மீரா பழைய கதவைத் திறந்தாள். புதிய பாதையைப் பார்த்து அவள் மகிழ்ந்தாள்."] * 5)
BIBLE = "மீரா ஒரு கடலோர நகரத்தில் மறைந்திருக்கும் கதவுகளைத் தேடும் இளம் ஆய்வாளர்."


class StudioWorkflow(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.folder / "store.db"
        self.enterContext(patch.multiple(studio, ROOT=self.folder, DB=str(self.db), MEDIA=str(self.folder / "media")))

    def test_owner_web_permissions_and_manual_draft(self):
        self.enterContext(patch.dict(os.environ, {"APP_SECRET": "t" * 64, "STORY_DB": str(self.db),
                                                "OWNER_TELEGRAM_ID": "10", "STUDIO_ENABLED": "true"}))
        if "app" not in sys.modules:
            self.addCleanup(sys.modules.pop,"app",None)
        app = importlib.import_module("app")
        self.enterContext(patch.object(app, "DB", str(self.db)))
        with closing(connect(self.db)) as db:
            init(db)
        payload = {"title": "கடலின் கதவு", "episode": 1, "bible": BIBLE, "script": SCRIPT,
                   "rights_reference": "Owned synthetic fixture"}
        headers = {"X-Story-Action": "library"}
        with app.app.test_client() as client:
            self.assertEqual(client.get("/api/owner/studio").status_code, 401)
            for uid, method in ((11, "telegram"), (10, "email")):
                with client.session_transaction() as session:
                    session.update(uid=uid, method=method, until=4102444800)
                self.assertEqual(client.get("/api/owner/studio").status_code, 403)
                self.assertEqual(client.get("/api/owner/intake").status_code, 403)
            with client.session_transaction() as session:
                session.update(uid=10, method="telegram", until=4102444800)
            with closing(connect(self.db)) as db, db:
                db.executemany("INSERT INTO telegram_inbox(chat,message) VALUES('10',?)", [(i,) for i in range(105)])
            first = client.get("/api/owner/intake").json
            second = client.get("/api/owner/intake?before=" + str(first["before"])).json
            self.assertEqual([r["message"] for r in first["items"]+second["items"]], list(reversed(range(105))))
            self.assertIsNone(second["before"])
            self.assertEqual(client.get("/api/owner/intake?before=-1").status_code, 400)
            self.assertEqual(client.post("/api/owner/studio", json=payload).status_code, 403)
            created = client.post("/api/owner/studio", json=payload, headers=headers)
            self.assertEqual(created.status_code, 201)
            self.assertEqual(created.json["status"], "draft")
            self.assertEqual(client.post("/api/owner/studio", json=payload, headers=headers).status_code, 409)
            url = "/api/owner/studio/" + created.json["story_id"] + "/1"
            self.assertEqual(client.get(url).json["script"], SCRIPT)
            self.assertEqual(client.get(url + "/audio").status_code, 404)
            self.assertEqual(client.post(url, json={"operation": "publish"}, headers=headers).status_code, 403)
            self.assertEqual(client.post(url, json={"operation": "narrate"}, headers=headers).json["status"], "queued")

    def test_document_extract_preserves_tamil_and_archive_order(self):
        path = self.folder / "chapter.docx"
        with ZipFile(path, "w") as book:
            book.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>மீரா</w:t><w:br/><w:t>கடல்</w:t></w:r></w:p></w:body></w:document>')
        self.assertEqual(extract(path), "மீரா\nகடல்")
        path = self.folder / "chapter.epub"
        with ZipFile(path, "w") as book:
            book.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="book/index.opf"/></rootfiles></container>')
            book.writestr("book/index.opf", '<package><manifest><item id="first" href="z.xhtml"/><item id="second" href="a.xhtml"/></manifest><spine><itemref idref="first"/><itemref idref="second"/></spine></package>')
            book.writestr("book/z.xhtml", '<html><body><p>முதல்</p><script>ignored</script></body></html>')
            book.writestr("book/a.xhtml", '<html><body><p>இரண்டு</p></body></html>')
        self.assertEqual(extract(path).split(), ["முதல்", "இரண்டு"])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg suite unavailable")
    def test_synthetic_wav_resume_and_real_video_encoding(self):
        from studio_video import render
        job = studio.queue("Synthetic", BIBLE, 1, SCRIPT, "Owned fixtures")
        wav = io.BytesIO()
        with wave.open(wav, "wb") as audio:
            audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            samples=(int(4000 * math.sin(2 * math.pi * 440 * i / 16000)) for i in range(19200))
            audio.writeframes(struct.pack("<19200h", *samples))
        (job / "part-0000.wav").write_bytes(wav.getvalue())
        with patch.dict(os.environ, {"STUDIO_MIN_AUDIO_SECONDS":"1", "STUDIO_MAX_AUDIO_SECONDS":"30",
                                    "STUDIO_VOICE_SPEED":"1", "STUDIO_TTS_URL":"http://fixture.local/tts",
                                    "STUDIO_TTS_TOKEN":"fixture"}), patch.object(studio, "post", return_value=wav.getvalue()) as tts:
            self.assertGreater(studio.synthesize(SCRIPT, job), 1)
        self.assertIn(" --> ", (job / "draft.srt").read_text())
        self.assertEqual(tts.call_count, len(studio.voice_plan(SCRIPT))-1)
        self.assertEqual(media_probe((job / "audio.mp3").read_bytes(), "audio")[1], "audio/mpeg")
        with self.assertRaises(ValueError):
            studio.wav_format(wav.getvalue()[:-8])
        studio.state(job, status="review", artifacts=artifact_hashes(job))
        self.assertEqual(media_probe(studio.export_m4a(job).read_bytes(),"audio")[1],"audio/mp4")
        images = self.folder / "licensed_images"
        images.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=128x96", "-frames:v", "1", "-threads", "1", str(images / "still.png")], check=True)
        (images / "ta.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nகடலின் கதைகள்\n")
        for aspect in ("16:9", "9:16"):
            manifest = {"rights_reference":"Owned fixtures", "scenes":[{"image":"still.png","motion":"push"}], "subtitles":"ta.srt"}
            output = render(job, manifest, images, aspect)
            result = json.loads(output.with_suffix(".json").read_text())
            self.assertEqual(result["sha256"], hashlib.sha256(output.read_bytes()).hexdigest())
            self.assertEqual(media_probe(output.read_bytes(), "video")[1], "video/mp4")
        from studio_video import clip,aligned
        self.assertTrue(clip(job,0,1).is_file())
        self.assertIn("00:00:00,100",aligned([{"start":0.1,"end":1.8,"text":"தமிழ்"}]))
        self.assertFalse(list(job.glob(".render-*")))


class ProviderRefund(unittest.TestCase):
    @patch.dict(os.environ, {"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11","STARS_REFUNDS_ENABLED":"true"})
    def test_uncertain_provider_call_and_reconciled_sales(self):
        import payment_review as payments
        from store import refund
        with closing(connect(":memory:")) as db:
            init(db)
            sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
            with db:
                db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
                db.execute("INSERT INTO episodes VALUES(?,1,'digest','audio.mp3')",(sid,))
            payments.set_package(db,10,sid,"monthly",30,50)
            order,_,_=payments.create(db,12,sid,"monthly")
            self.assertTrue(payments.record(db,12,{'currency':'XTR','invoice_payload':order,'total_amount':50,'telegram_payment_charge_id':'fixture-charge'}))
            payments.approve(db,11,order,now=500)
            payments.approve(db,10,order,now=510)
            calls=[]
            def interrupted(method,**fields):
                calls.append((method,fields))
                raise TimeoutError()
            self.assertEqual(payments.request_refund(db,10,order,"Approved test refund",interrupted),"awaiting_provider")
            self.assertEqual(payments.request_refund(db,10,order,"Approved test refund",self.fail),"awaiting_provider")
            self.assertEqual(len(calls),1)
            self.assertEqual(payments.reviewed_sales(db,now=600)[0]["stars_after_refunds"],50)
            refund(db,"fixture-charge",12)
            self.assertEqual(payments.request_refund(db,10,order,"Already confirmed",self.fail),"refunded")
            row=payments.reviewed_sales(db,now=600)[0]
            self.assertEqual((row["stars_approved"],row["stars_refunded"],row["stars_after_refunds"]),(50,50,0))
            self.assertEqual(db.execute("SELECT revoked FROM grants WHERE charge='fixture-charge'").fetchone()[0],1)


class CatalogueAccess(unittest.TestCase):
    @patch.dict(os.environ,{"OWNER_TELEGRAM_ID":"10"})
    def test_batched_catalogue_honors_combo_and_preview_visibility(self):
        import customer_experience
        from media_controls import hide_episode
        from owner_controls import block,update
        from release_services import set_preview
        with closing(connect(":memory:")) as db:
            init(db)
            sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
            with db:
                db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
                db.execute("INSERT INTO episodes VALUES(?,1,'digest','fixture.mp3')",(sid,))
                db.execute("INSERT INTO grants(user_id,story_id,charge) VALUES(7,'combo:fixture','charge')")
                db.execute("INSERT INTO combo_grant_items VALUES('charge',?)",(sid,))
            set_preview(db,10,sid,"audio",1,True)
            def entry(uid):
                return next((item for item in customer_experience.catalogue(db,uid,False)
                             if item["id"]==sid),None)
            self.assertTrue(entry(7)["unlocked"])
            self.assertFalse(entry(8)["unlocked"])
            self.assertEqual(entry(8)["previews"],[{"kind":"audio","number":1}])
            hide_episode(db,10,sid,"audio",1,True,"fixture")
            self.assertFalse(entry(8)["previews"])
            block(db,10,sid,7,True,"fixture")
            self.assertFalse(entry(7)["unlocked"])
            update(db,10,sid,"archived",True)
            self.assertIsNone(entry(8))
