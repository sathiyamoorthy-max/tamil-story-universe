import unittest,re
from studio_cast import plan,description

class VoicePlanTests(unittest.TestCase):
    def test_preserve_text(self):
        text='அவன் வந்தான். “எங்கே போகிறாய்?” என்று கேட்டாள். "நில்!"'
        result=plan(text,True)
        self.assertEqual(re.sub(r"\s+","","".join(t for _,t in result)),re.sub(r"\s+","",text))
        self.assertEqual([p for p,t in result],["narration","question","narration","urgent"])
    def test_default_and_profiles(self):
        self.assertEqual(plan("தமிழ் கதை",False),[("narration","தமிழ் கதை")])
        self.assertIn("Jaya",description("narration"))
        self.assertIn("Kavitha",description("dialogue"))
        with self.assertRaises(ValueError): description("unknown")
