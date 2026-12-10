import sqlite3,unittest
from unittest.mock import patch
from store import init,allowed
from payment_review import set_package,create,claim_checkout,packages
from playback_access import access_state
from owner_controls import update,block,set_plan,set_payments,payments_open,detail
class OwnerControlsTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11"})
    def test_controls(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,));db.execute("INSERT INTO episodes VALUES(?,1,'x','x.mp3')",(sid,));db.execute("INSERT INTO grants(user_id,story_id,charge) VALUES(1,?,'life')",(sid,));db.commit()
        set_package(db,10,sid,"weekly",15,20)
        with self.assertRaises(ValueError):update(db,11,sid,"title","Changed")
        update(db,10,sid,"title","Unique Renamed Series")
        self.assertTrue(allowed(db,1,sid));self.assertEqual(detail(db,10,sid)["title"],"Unique Renamed Series")
        order,_,_=create(db,2,sid,"weekly")
        set_plan(db,10,sid,"weekly",False)
        self.assertEqual(packages(db,sid),[]);self.assertFalse(claim_checkout(db,order,"q"))
        set_package(db,10,sid,"weekly",17,25)
        self.assertEqual(packages(db,sid),[])
        set_plan(db,10,sid,"weekly",True)
        update(db,10,sid,"archived",True)
        self.assertTrue(allowed(db,1,sid))
        with self.assertRaises(ValueError):create(db,2,sid,"weekly")
        update(db,10,sid,"archived",False)
        block(db,10,sid,1,True,"test")
        self.assertFalse(allowed(db,1,sid));self.assertFalse(access_state(db,1,sid)["allowed"])
        block(db,10,sid,1,False,"restore")
        self.assertTrue(allowed(db,1,sid))
        update(db,10,sid,"playback",False);self.assertFalse(allowed(db,1,sid))
        update(db,10,sid,"playback",True);self.assertTrue(allowed(db,1,sid))
        set_payments(db,10,False);self.assertFalse(payments_open(db,True))
        set_payments(db,10,True);self.assertTrue(payments_open(db,True));self.assertFalse(payments_open(db,False))
        self.assertGreater(db.execute("SELECT COUNT(*) FROM owner_audit").fetchone()[0],5)
