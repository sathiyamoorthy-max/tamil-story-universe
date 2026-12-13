import json
import os
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import universe
import studio
from studio_jobs import file_digest


class Universe(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio,"ROOT",self.root))
        self.script="மாலை நேரம் அவள் கையில் ஒரு வெள்ளி மோதிரம் இருந்தது. "*5
        self.job=studio.queue("வானம்","கதையின் தொடக்கம் ஒரு பழைய அரண்மனையில் நிகழ்கிறது.",1,self.script)

    def test_canon_preconditions(self):
        doc={"characters":{"அரசி":"மதுரை"},"cast":{"அரசி":"female"},"day":7,"rules":{"வானம்":"நீலம்"}}
        universe.save(self.job,doc)
        state=universe.context(self.job,doc)
        path=self.job/"universe.json"
        path.write_text(json.dumps(state))
        (self.job/"approved").touch()
        (self.job/"canon.sha256").write_text(file_digest(path))
        job=self.job.parent/"2"
        for change in ({"rules":{"வானம்":"மஞ்சள்"}},{"day":6},{"changes":{"characters/அரசி":["கோவை","சேலம்"]}}):
            with self.assertRaises(ValueError):universe.context(job,change)
        next_state=universe.context(job,{"changes":{"characters/அரசி":["மதுரை","சேலம்"]}})
        self.assertEqual(next_state["facts"]["characters"]["அரசி"],"சேலம்")
        path.write_text("{}")
        with self.assertRaises(ValueError):universe.context(job,{})

    def test_cast_and_expired_consent(self):
        plan={"characters":{"கவி":"மாலுமி"},"cast":{"கவி":"custom-kavi"},"dialogue":[["கவி","fear"]]}
        ctx=universe.context(self.job,universe.validate(plan))
        self.assertEqual(universe.pieces('மழை. “ஓடு!”',plan,ctx)[1],("custom-kavi:fear","“ஓடு!”"))
        with self.assertRaises(ValueError):universe.pieces("மழை",plan,ctx)
        p=self.root/"consent.json"
        entry=dict(owner="actor",model_revision="1",approved=True,commercial_narration=True,revoked=False,consent_reference="consent",expires=4102444800)
        with patch.dict(os.environ,STUDIO_CUSTOM_ENABLED="true",STUDIO_CONSENT_REGISTRY=str(p)):
            for expires,revoked in [(0,False),(4102444800,True),(4102444800,False)]:
                p.write_text(json.dumps({"custom-kavi":dict(entry,expires=expires,revoked=revoked)}))
                if not expires or revoked:
                    with self.assertRaises(ValueError):universe.voices(plan,ctx)
                else:self.assertTrue(universe.voices(plan,ctx)["custom-kavi"])

    def test_split_and_revision(self):
        book=self.root/"book.txt"
        book.write_text("அத்தியாயம் ௧\n"+self.script+"\nChapter 2\n"+self.script)
        self.assertEqual(len(universe.chapters(book)),2)
        studio.state(self.job,status="failed")
        (self.job/"part-0000.wav").touch()
        studio.transition(self.job,"rerender")
        self.assertEqual((self.job/"script.txt").read_text(),self.script)
        self.assertFalse((self.job/"part-0000.wav").exists())

    @patch.dict(os.environ,OLLAMA_URL="http://localhost:11434",STUDIO_LLM_MODEL="fixture")
    def test_private_outline(self):
        from story_planner import suggest
        data={"title":"அலை","bible":self.script,"characters":{"அ":"பெண்","ஆ":"மீனவர்"},
              "rules":{"மழை":"இரவில்"},"locations":{"கடல்":"தெற்கு"},
              "episodes":[{"day":3,"plan":"படகைக் கண்டாள்"},{"day":4,"plan":"புயல் வந்தது"}]}
        def answer(url,payload,timeout):
            self.assertEqual(payload["format"],"json")
            return json.dumps({"response":json.dumps(data)})
        result=suggest("கடலில் எழுந்த வழி","மர்மம்",2,answer)
        self.assertFalse(result["reviewed"])
        self.assertIn("characters",result["plans"][0])
        planned=studio.queue(result["title"],result["bible"],1,chapter_plan=result["plans"][0])
        self.assertEqual(universe.read_plan(planned)["day"],3)
        data["episodes"][1]["day"]=1
        with self.assertRaises(ValueError):suggest("கடலில் எழுந்த வழி","மர்மம்",2,answer)
