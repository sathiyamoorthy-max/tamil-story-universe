import unittest
from import_qa import verify_transcript
class ImportQATests(unittest.TestCase):
    def test_match_and_mismatch(self):
        text="அவன் வீட்டிற்கு சென்றான். அவள் கதவை திறந்தாள். "*8
        self.assertTrue(verify_transcript("dummy",{"reference_text":text},lambda p:text)["passed"])
        with self.assertRaises(ValueError): verify_transcript("dummy",{"reference_text":text},lambda p:"போர் நடந்தது")
        with self.assertRaises(ValueError): verify_transcript("dummy",{},lambda p:text)
