"""Optional client contract with actual Telethon types, no transport or user session."""
import asyncio
from datetime import datetime,timezone
from pathlib import Path
import sys
from types import SimpleNamespace

from telethon.tl import types
from telethon.tl.custom.file import File
from telethon import TelegramClient,functions
from telethon.tl.types.messages import MessagesSlice
from telethon.sessions import MemorySession


sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from history_reader import scan
from channel_sync import metadata


def example():
    doc=types.Document(id=200,access_hash=1,file_reference=b"",date=datetime.now(timezone.utc),
        mime_type="audio/mpeg",size=12000,dc_id=1,attributes=[
        types.DocumentAttributeAudio(duration=32,title="Episode 505"),
        types.DocumentAttributeFilename("AVATAR_Ep_505.mp3")])
    return SimpleNamespace(id=905,file=File(doc),document=doc,message="AVATAR 505")


async def test():
    # Keep the unconnected client entirely in memory. No network method is invoked.
    client=TelegramClient(MemorySession(),1,"0"*32,receive_updates=False,flood_sleep_threshold=0)
    iterator=client.iter_messages(types.PeerChannel(123),min_id=0,max_id=906,reverse=True,limit=100)
    assert iterator.reverse and iterator.limit==100
    class Local:
        async def get_messages(self,peer,limit):return [example()]
        async def iter_messages(self,peer,**kw):yield example()
    page=await scan(Local(),SimpleNamespace(id=123,broadcast=True),dict(chat="-100123",cursor=0,ceiling=0))
    row=metadata(page["posts"][0])
    assert (row["number"],row["seconds"],row["bytes"])==(505,32,12000)
    assert "access_hash" not in str(page) and "file_reference" not in str(page)
    print("PASS isolated Telethon metadata conversion with real client types")


asyncio.run(test())

# A clipped reverse offset may return part of the preceding page. Exercise the
# library iterator, mocking only the MTProto request rather than the iterator.
now=datetime.now(timezone.utc)
source=types.Channel(id=123,title="Test",photo=types.ChatPhotoEmpty(),date=now,broadcast=True,access_hash=444)
def make_msg(mid):
    doc=types.Document(id=mid,access_hash=1,file_reference=b"",date=now,mime_type="audio/mpeg",size=1024,dc_id=1,
        attributes=[types.DocumentAttributeAudio(duration=30,title=f"Episode {mid}"),types.DocumentAttributeFilename(f"test_{mid}.mp3")])
    return types.Message(id=mid,peer_id=types.PeerChannel(123),date=now,message=f"Ep {mid}",media=types.MessageMediaDocument(document=doc))
class Local(TelegramClient):
    async def __call__(self,request,*args,**kw):
        assert isinstance(request,functions.messages.GetHistoryRequest),type(request)
        ids=[i for i in range(1,308) if i not in (3,6,14,111,201)]
        ids.reverse()
        start=0 if not request.offset_id else sum(x>=request.offset_id for x in ids)
        start=max(0,start+request.add_offset)
        return MessagesSlice(count=len(ids),messages=[make_msg(mid) for mid in ids[start:start+request.limit]],topics=[],chats=[source],users=[])
async def pagination():
    client=Local(MemorySession(),1,"0"*32,receive_updates=False,flood_sleep_threshold=0)
    job=dict(chat="-100123",cursor=0,ceiling=0,generation=1)
    numbers=[]
    for index in range(10):
        page=await scan(client,source,job)
        numbers.extend([metadata(item)['number'] for item in page['posts']])
        print('page',index+1,len(page['posts']),page['ids'][:1],page['ids'][-1:])
        if page["done"]:break
        job.update(cursor=page["ids"][-1],ceiling=page["ceiling"])
    assert numbers==[i for i in range(1,308) if i not in (3,6,14,111,201)]
    reverse=[m.id async for m in client.iter_messages(source,limit=None,max_id=308,reverse=False,wait_time=0)]
    assert numbers==reverse[::-1]
    print("PASS actual Telethon forward and reverse pagination, 302 simulated records with gaps. No network.")
asyncio.run(pagination())
