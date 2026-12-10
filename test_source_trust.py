import unittest,hmac,hashlib
from source_trust import canonical,verify_manifest

class TrustTests(unittest.TestCase):
    def test_signed_manifest(self):
        key="x"*48
        m={"story_id":"abc","episode":1,"authorized":True,"sha256":"0"*64}
        m["signature"]=hmac.new(key.encode(),canonical(m),hashlib.sha256).hexdigest()
        verify_manifest(m,key)
        with self.assertRaises(ValueError): verify_manifest(dict(m,episode=2),key)
        with self.assertRaises(ValueError): verify_manifest(m,"wrong"*10)
        with self.assertRaises(ValueError): verify_manifest(m,"")
        with self.assertRaises(ValueError): verify_manifest({"episode":1},key)
