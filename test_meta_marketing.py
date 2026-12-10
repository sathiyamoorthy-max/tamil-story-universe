import sqlite3,unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from store import init
from meta_marketing import run,image_url
class MarketingTests(unittest.TestCase):
    def test_publish_once(self):
        db=sqlite3.connect(":memory:");init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
        db.execute("INSERT INTO episodes VALUES(?,1,'x','x.mp3')",(sid,));db.commit()
        e={"META_MARKETING_ENABLED":"true","META_FB_PAGE_ID":"123","META_FB_PAGE_TOKEN":"token","META_IG_ACCOUNT_ID":"456","META_IG_TOKEN":"token","META_PUBLIC_ASSET_HOST":"assets.example.com"}
        c=[{"story_id":sid,"public_promotion_rights_confirmed":True,"image_url":"https://assets.example.com/story.jpg"}]
        calls=[]
        def api(a,edge,data,t,env):calls.append(edge);return "123"
        now=datetime(2026,12,10,19,tzinfo=ZoneInfo("Asia/Kolkata"))
        self.assertEqual(run(db,c,e,api,now),["facebook","instagram"])
        self.assertEqual(run(db,c,e,api,now),[])
        self.assertEqual(calls,["feed","media","media_publish"])
        self.assertIsNone(image_url("https://other.example.com/a.jpg",e))
