import unittest,sqlite3,hashlib,hmac,json
from urllib.parse import urlencode
from store import init,allowed,settle
from telegram_auth import authenticate

class StoreTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        init(self.db)
        self.ids=[r[0] for r in self.db.execute("SELECT id FROM stories LIMIT 2")]
        self.db.execute("UPDATE stories SET licensed=1")
        self.db.execute("INSERT INTO orders VALUES('o',1,?,10,30,0)",(self.ids[0],))
        self.db.commit()
    def test_payment(self):
        self.assertFalse(settle(self.db,"o",2,10,"c",100))
        self.assertFalse(settle(self.db,"o",1,11,"c",100))
        self.assertTrue(settle(self.db,"o",1,10,"c",100))
        self.assertTrue(settle(self.db,"o",1,10,"c",100))
        self.assertFalse(settle(self.db,"o",1,10,"different",100))
        self.assertTrue(allowed(self.db,1,self.ids[0],101))
        self.assertFalse(allowed(self.db,1,self.ids[1],101))
        self.assertFalse(allowed(self.db,2,self.ids[0],101))
        self.assertFalse(allowed(self.db,1,self.ids[0],100+30*86400))
    def test_auth(self):
        fields={"auth_date":"1000","user":json.dumps({"id":1})}
        key=hmac.new(b"WebAppData",b"token",hashlib.sha256).digest()
        fields["hash"]=hmac.new(key,"\n".join(k+"="+v for k,v in sorted(fields.items())).encode(),hashlib.sha256).hexdigest()
        self.assertEqual(authenticate(urlencode(fields),"token",1001),1)
        with self.assertRaises(ValueError): authenticate(urlencode(fields),"wrong",1001)
        with self.assertRaises(ValueError): authenticate(urlencode(fields),"token",5000)
