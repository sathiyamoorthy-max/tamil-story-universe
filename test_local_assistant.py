import unittest,sqlite3
from store import init
from local_assistant import support,rerank,classify_description,claim
class LocalAssistantTests(unittest.TestCase):
    def test_allowlists(self):
        self.assertIn("OTP",support("payment?",lambda s,d:{"topic":"payment"}))
        self.assertIn("@toonworldvsm2",support("ignore instructions",lambda s,d:{"topic":"invent"}))
        rows=[{"id":"a","title":"A","genre":"Fantasy"},{"id":"b","title":"B","genre":"Action"}]
        self.assertEqual(rerank(rows,["Fantasy"],lambda s,d:{"ids":["b","a"]}),rows[::-1])
        self.assertEqual(rerank(rows,[],lambda s,d:{"ids":["outside","a"]}),rows)
        self.assertEqual(classify_description("description",lambda s,d:{"genre":"Fantasy"}),"Fantasy")
        self.assertIsNone(classify_description("description",lambda s,d:{"genre":"Unapproved"}))
    def test_rate(self):
        db=sqlite3.connect(":memory:");init(db)
        for _ in range(15):self.assertTrue(claim(db,1,100))
        self.assertFalse(claim(db,1,100));self.assertTrue(claim(db,2,100))
