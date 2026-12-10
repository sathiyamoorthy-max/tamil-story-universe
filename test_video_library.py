import sqlite3,unittest,json,hashlib
from unittest.mock import patch
from store import init,allowed
from telegram_vault import enqueue
from video_library import ingest,playback
class VideoTests(unittest.TestCase):
    def test_video_same_episode_as_audio(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,));db.execute("INSERT INTO episodes VALUES(?,1,'audio','audio.mp3')",(sid,));db.commit()
        env={"TELEGRAM_VAULT_ENABLED":"true","TELEGRAM_VAULT_CHAT_ID":"-1002","TELEGRAM_STORY_CHANNELS_JSON":"{}","TELEGRAM_VAULT_SOURCES_JSON":json.dumps({"-1001":{"rights_reference":"fixture","aliases":{"Avatar":sid}}})}
        data=b"testvideo";sha=hashlib.sha256(data).hexdigest()
        with patch.dict("os.environ",env):
            m={"chat":{"id":-1001},"message_id":1,"caption":"Avatar Ep 1.mp4","video":{"file_id":"v","file_unique_id":"u","file_size":9}}
            self.assertTrue(enqueue(db,m))
            self.assertEqual(db.execute("SELECT kind FROM vault_media_kind").fetchone()[0],"video")
            row=db.execute("SELECT * FROM telegram_inbox").fetchone()
            ingest(db,row,lambda *a,**k:{"message_id":3},lambda f:data,lambda d,k:(sha,"video/mp4",None))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM episodes").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM video_assets").fetchone()[0],1)
            self.assertFalse(allowed(db,1,sid))
            with patch("telegram_vault.fetch_audio",return_value=data):self.assertEqual(playback(db,sid,1).read(),data)
