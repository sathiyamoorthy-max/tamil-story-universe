import unittest,tempfile,json
from pathlib import Path
from studio_sfx import load_rules,cues
class SoundCueTests(unittest.TestCase):
    def test_cues(self):
        rules=[{"keyword":"மழை","path":"rain.wav","gain":.08,"digest":"x"}]
        result=cues([("narration","தொடக்கம்"),("narration","மழை பெய்தது"),("narration","மழை பெய்தது")],[13,13,13],rules,1.3)
        self.assertEqual(len(result),1)
        self.assertAlmostEqual(result[0]["at"],10)
    def test_rights(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"rain.wav").write_bytes(b"fixture")
            rule={"keyword":"rain","file":"rain.wav","gain":.08,"rights_confirmed":True}
            (p/"rules.json").write_text(json.dumps([rule]))
            self.assertEqual(len(load_rules(p)),1)
            (p/"rules.json").write_text(json.dumps([dict(rule,rights_confirmed=False)]))
            with self.assertRaises(ValueError):load_rules(p)
            (p/"rules.json").write_text(json.dumps([dict(rule,file="../rain.wav")]))
            with self.assertRaises(ValueError):load_rules(p)
