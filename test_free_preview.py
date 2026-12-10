import sqlite3,unittest
from unittest.mock import patch
from store import init,allowed
from release_services import set_preview,preview_allowed
from media_controls import hide_episode
from owner_controls import block
class FreePreviewTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10"})
    def test_scope(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
        for n in (1,2):db.execute("INSERT INTO episodes VALUES(?,?,?,?)",(sid,n,str(n),str(n)+".mp3"))
        db.commit()
        with self.assertRaises(ValueError):set_preview(db,1,sid,"audio",1,True)
        set_preview(db,10,sid,"audio",1,True)
        self.assertTrue(preview_allowed(db,1,sid,"audio",1))
        self.assertFalse(preview_allowed(db,1,sid,"audio",2))
        self.assertFalse(allowed(db,1,sid))
        block(db,10,sid,1,True,"fixture")
        self.assertFalse(preview_allowed(db,1,sid,"audio",1))
        self.assertTrue(preview_allowed(db,2,sid,"audio",1))
        hide_episode(db,10,sid,"audio",1,True,"fixture")
        self.assertFalse(preview_allowed(db,2,sid,"audio",1))
