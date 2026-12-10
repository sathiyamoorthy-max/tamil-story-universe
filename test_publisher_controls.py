import unittest,sqlite3
from unittest.mock import patch
from store import init
from media_controls import create_series,license_series,set_source,source_list,set_route
from telegram_vault import source_config,enqueue
class PublisherControlTests(unittest.TestCase):
    @patch.dict("os.environ",{"OWNER_TELEGRAM_ID":"10","TELEGRAM_VAULT_ENABLED":"true","TELEGRAM_VAULT_CHAT_ID":"-1002","TELEGRAM_VAULT_SOURCES_JSON":"{}","TELEGRAM_STORY_CHANNELS_JSON":"{}"})
    def test_authorized_aliases(self):
        db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row;init(db)
        a=create_series(db,10,"Source Alpha","original","fixture")
        b=create_series(db,10,"Source Beta","original","fixture")
        license_series(db,10,a,True)
        def api(method,**kw):
            if method=="getChat":return {"id":int(kw["chat_id"]),"type":"channel"}
            if method=="getMe":return {"id":99}
            if method=="getChatMember":return {"status":"administrator","can_post_messages":True}
            raise AssertionError(method)
        set_source(db,10,a,"-1003","Alpha","fixture",True,api)
        set_source(db,10,b,"-1003","Beta","fixture",True,api)
        self.assertEqual(source_list(db,10,a),[{"chat":"-1003","alias":"Alpha"}])
        with self.assertRaises(ValueError):set_source(db,10,b,"-1003","alpha","fixture",True,api)
        with self.assertRaises(ValueError):set_route(db,10,a,"-1003","fixture",api)
        with self.assertRaises(ValueError):set_source(db,11,a,"-1004","Alpha","fixture",True,api)
        set_source(db,10,a,"-1003","Alpha","disabled",False)
        self.assertEqual(source_config("-1003",db)["aliases"],{"Beta":b})
        set_source(db,10,b,"-1003","Beta","disabled",False)
        self.assertIsNone(source_config("-1003",db))
