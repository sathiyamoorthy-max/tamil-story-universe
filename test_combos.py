import sqlite3,unittest
from store import init,allowed,settle,refund
from combos import create_order,checkout_ready
class ComboTests(unittest.TestCase):
    def test_snapshot_and_refund(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        a,b,c=[r[0] for r in db.execute("SELECT id FROM stories LIMIT 3")]
        for i,s in enumerate((a,b,c)):
            db.execute("UPDATE stories SET licensed=1 WHERE id=?",(s,))
            db.execute("INSERT INTO episodes VALUES(?,1,?,?)",(s,str(i),str(i)+".mp3"))
        db.commit()
        offer={"stories":[a,b],"stars":20,"plan":"lifetime"}
        order,stars,plan=create_order(db,42,"test",offer,30)
        offer["stories"]=[b,c]
        self.assertTrue(checkout_ready(db,order))
        self.assertFalse(settle(db,order,43,20,"charge",100))
        self.assertTrue(settle(db,order,42,20,"charge",100))
        self.assertTrue(allowed(db,42,a,101));self.assertTrue(allowed(db,42,b,101))
        self.assertFalse(allowed(db,42,c,101));self.assertFalse(allowed(db,43,a,101))
        refund(db,"charge",42)
        self.assertFalse(allowed(db,42,a,102));self.assertFalse(allowed(db,42,b,102))
