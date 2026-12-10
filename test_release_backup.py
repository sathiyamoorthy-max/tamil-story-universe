import unittest,tempfile
from pathlib import Path
from studio_release import eligible
from private_backup import backup
class ReleaseBackupTests(unittest.TestCase):
    def test_gate(self):
        m={"original":True,"story_id":"own-a","title":"A","bible":"text"}
        s={"status":"review","qa":{"passed":True},"continuity":{"passed":True}}
        c=[{"title":"A","bible":"text","enabled":True,"original_rights_confirmed":True,"auto_publish_approved":True}]
        self.assertTrue(eligible(m,s,c,True))
        self.assertFalse(eligible(m,s,c,False))
        self.assertFalse(eligible(m,dict(s,qa={"passed":False}),c,True))
        self.assertFalse(eligible(dict(m,story_id="external"),s,c,True))
        self.assertFalse(eligible(dict(m,bible="different"),s,c,True))
        self.assertFalse(eligible(m,s,[],True))
    def test_reject_same_directory(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            with self.assertRaises(ValueError): backup(p/"store.db",p/"media",p)
