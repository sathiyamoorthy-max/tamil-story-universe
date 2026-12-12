import base64
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import campaigns
import operations
import storyboard
import studio_image


class ProductionTools(unittest.TestCase):
    def setUp(self):
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_render_quota_and_character_seed(self):
        with patch.dict(os.environ,STUDIO_DAILY_CHAPTER_LIMIT="1",STUDIO_MIN_FREE_MB="0"):
            operations.reserve_work(self.folder,"chapter","first")
            operations.reserve_work(self.folder,"chapter","first")
            with self.assertRaises(ValueError):operations.reserve_work(self.folder,"chapter","second")
        (self.folder/"universe.json").write_text(json.dumps({"facts":{"characters":{"கவி":"நீலச் சட்டை"}}}))
        scene={"characters":["கவி"],"direction":"காடு"}
        prompt,seed=storyboard.illustration(self.folder,scene,"watercolor")
        self.assertIn("நீலச் சட்டை",prompt)
        self.assertEqual(seed,storyboard.illustration(self.folder,dict(scene,direction="கடல்"),"watercolor")[1])
        with self.assertRaises(ValueError):storyboard.illustration(self.folder,dict(scene,characters=["unknown"]),"watercolor")

    def test_image_adapter_and_provenance(self):
        png=subprocess.check_output(["ffmpeg","-v","error","-f","lavfi","-i","color=s=768x768:c=blue",
               "-frames:v","1","-threads","1","-f","image2pipe","-vcodec","png","-"])
        def endpoint(url,body,*args,**kwargs):
            self.assertTrue(url.endswith("/sdapi/v1/txt2img"))
            self.assertEqual(body["seed"],13)
            return json.dumps({"images":[base64.b64encode(png).decode()],"info":'{"seed":13}'})
        with patch.object(studio_image,"ROOT",self.folder),patch.object(studio_image,"post",endpoint),patch.dict(
              os.environ,STUDIO_IMAGE_ENABLED="true",STUDIO_IMAGE_URL="http://localhost:9999",
              STUDIO_IMAGE_MODEL="fixture",STUDIO_MIN_FREE_MB="0"):
            path=studio_image.generate("cover","original","1:1","test",13)
            self.assertFalse(json.loads(path.with_suffix(".json").read_text())["reviewed"])
            with self.assertRaises(ValueError):studio_image.generate("cover","original","1:1","test",13)

    def test_private_upload_and_destinations(self):
        path=self.folder/"promo.mp4"
        path.write_bytes(b"synthetic adapter fixture")
        from gateway import digest
        item=dict(asset=path.name,sha256=digest(path),title="மாலை",caption="தமிழ்")
        def send(url,token,data,*args):
            if isinstance(data,dict):
                self.assertEqual(data["status"]["privacyStatus"],"private")
                return "https://www.googleapis.com/upload/test"
            self.assertEqual(data.read(),path.read_bytes())
            return {"id":"video"}
        with patch.dict(os.environ,PROMO_VIDEO_ROOT=str(self.folder),YOUTUBE_OAUTH_TOKEN="fixture"):
            self.assertEqual(campaigns.publish("youtube",item,os.environ,send),"video")
            with self.assertRaises(ValueError):campaigns.publish("youtube",item,os.environ,lambda *a:"https://other.example.org/")
        with patch("telegram_vault.api",return_value={"message_id":44}) as api:
            self.assertEqual(campaigns.publish("main",item,{"CAMPAIGN_MAIN_CHANNEL":"@example"}),44)
            api.assert_called_once_with("sendMessage",chat_id="@example",text="தமிழ்")
        with patch("meta_marketing.graph",side_effect=["container","post"]):
            post=campaigns.publish("instagram",dict(item,asset="https://public.example.org/story.jpg"),
                dict(META_IG_ACCOUNT_ID="456",META_IG_TOKEN="fixture",META_PUBLIC_ASSET_HOST="public.example.org"))
            self.assertEqual(post,"post")

    def test_config_and_database_report(self):
        from preflight import checks
        from store import connect,init
        from contextlib import closing
        self.assertFalse(checks({"BRIDGE_KEYS_JSON":"corrupt"})["bridge_settings"])
        with closing(connect(self.folder/"db")) as db:
            init(db)
            init(db)
            r=operations.report(db,self.folder)
            self.assertIsNone(r["backup_age_hours"])
            self.assertEqual(r["journal"],"wal")
            self.assertIsNone(db.execute("PRAGMA foreign_key_check").fetchone())
