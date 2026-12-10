import sqlite3,unittest
from unittest.mock import patch
from store import init
from subscriber_channel import invite,join,revoke_expired,reminders
class SubscriberTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:");self.db.row_factory=sqlite3.Row;init(self.db)
        self.db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(1,'*',200,'test')")
        self.db.commit();self.calls=[]
    def api(self,method,**data):
        self.calls.append((method,data))
        return {"invite_link":"https://t.me/+test"} if method=="createChatInviteLink" else {"status":"member"} if method=="getChatMember" else True
    @patch.dict("os.environ",{"SUBSCRIBER_CHANNEL_ENABLED":"true","SUBSCRIBER_CHANNEL_ID":"-100123","RENEWAL_REMINDERS_ENABLED":"true"})
    def test_membership(self):
        self.assertIsNone(invite(self.db,2,self.api,100))
        link=invite(self.db,1,self.api,100)
        q={"chat":{"id":-100123},"from":{"id":2},"invite_link":{"invite_link":link}}
        self.assertTrue(join(self.db,q,self.api,101));self.assertEqual(self.calls[-1][0],"declineChatJoinRequest")
        q["from"]["id"]=1
        self.assertTrue(join(self.db,q,self.api,101))
        revoke_expired(self.db,self.api,201);self.assertEqual(self.calls[-1][0],"banChatMember")
    @patch.dict("os.environ",{"RENEWAL_REMINDERS_ENABLED":"true"})
    def test_reminder(self):
        self.db.execute("INSERT INTO renewal_preferences VALUES(1,1)");self.db.commit()
        reminders(self.db,self.api,100);reminders(self.db,self.api,101)
        self.assertEqual(len(self.calls),1)
