import unittest,sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch
from store import init,allowed
from payment_review import set_package,create,record,approve,init_review
class RollingPassTests(unittest.TestCase):
    def test_migration(self):
        db=sqlite3.connect(":memory:")
        db.execute("CREATE TABLE series_packages(story_id TEXT,plan TEXT CHECK(plan IN ('monthly','lifetime')),rupees INTEGER,stars INTEGER,enabled INTEGER,PRIMARY KEY(story_id,plan))")
        db.execute("INSERT INTO series_packages VALUES('old','monthly',30,50,1)");db.commit()
        init_review(db)
        self.assertEqual(db.execute("SELECT rupees FROM series_packages").fetchone()[0],30)
        db.execute("INSERT INTO series_packages VALUES('old','weekly',15,20,1)")
        init_review(db)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM series_packages").fetchone()[0],2)
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","PAYMENT_ADMIN_IDS":"11"})
    def test_full_validity_and_expiry(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,));db.execute("INSERT INTO episodes VALUES(?,1,'x','x.mp3')",(sid,));db.commit()
        tz=ZoneInfo("Asia/Kolkata")
        for i,(date,plan,days) in enumerate([(datetime(2026,12,30,10,tzinfo=tz),"monthly",30),(datetime(2027,2,5,10,tzinfo=tz),"monthly",30),(datetime(2027,2,26,10,tzinfo=tz),"weekly",7)]):
            uid=i+1;now=int(date.timestamp())
            set_package(db,10,sid,plan,30,50)
            order,stars,d=create(db,uid,sid,plan,calendar=True)
            self.assertEqual(d,days)
            self.assertTrue(record(db,uid,{"currency":"XTR","invoice_payload":order,"total_amount":stars,"telegram_payment_charge_id":"charge"+str(i)},now-100))
            self.assertEqual(approve(db,11,order,now-50)[0],"pending")
            self.assertFalse(allowed(db,uid,sid,now-1))
            self.assertEqual(approve(db,10,order,now)[0],"active")
            expiry=db.execute("SELECT expires FROM grants WHERE charge=?",("charge"+str(i),)).fetchone()[0]
            self.assertEqual(expiry,now+days*86400)
            self.assertTrue(allowed(db,uid,sid,expiry-1))
            self.assertFalse(allowed(db,uid,sid,expiry))
