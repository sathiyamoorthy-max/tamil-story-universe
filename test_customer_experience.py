import unittest,sqlite3
from store import init
from customer_experience import save,recent,next_episode,matches
from media_controls import hide_episode
from unittest.mock import patch
class CustomerExperienceTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10"})
    def test_resume_and_gaps(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
        for n in (1,2,4):db.execute("INSERT INTO episodes VALUES(?,?,?,?)",(sid,n,str(n),str(n)+".mp3"))
        db.execute("INSERT INTO video_assets VALUES(?,1,'v','f','u','-1002',1)",(sid,))
        db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(1,?,1000,'g')",(sid,));db.commit()
        save(db,1,sid,"audio",1,90,True,100)
        save(db,1,sid,"video",1,42,False,101)
        rows=recent(db,1,102)
        self.assertEqual([(r["kind"],r["episode"],r["seconds"]) for r in rows],[("video",1,42),("audio",2,0)])
        self.assertEqual(next_episode(db,1,sid,"audio",1,102),2)
        self.assertIsNone(next_episode(db,1,sid,"audio",2,102))
        self.assertEqual(recent(db,2,102),[])
        self.assertEqual(recent(db,1,1000),[])
        with self.assertRaises(PermissionError):save(db,2,sid,"audio",1,0,False,102)
        hide_episode(db,10,sid,"audio",2,True,"fixture")
        self.assertIsNone(next_episode(db,1,sid,"audio",1,102))
        self.assertTrue(matches("avatar fantasy","அவதார்","AVATAR","Fantasy"))
        self.assertFalse(matches("king","AVATAR"))
