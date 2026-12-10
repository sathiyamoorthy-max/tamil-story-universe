import unittest
from studio_qa import compare
class QATests(unittest.TestCase):
    def test_matching(self):
        a="அவன் வீட்டிற்கு சென்றான். அவள் கதவை திறந்தாள்."
        self.assertTrue(compare(a,a)["passed"])
        self.assertFalse(compare(a,"மழை பெய்கிறது")["passed"])
        self.assertFalse(compare(a,"")["passed"])
