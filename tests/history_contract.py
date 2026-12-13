"""Optional client contract with actual Telethon types, no transport or user session."""
import asyncio
from datetime import datetime,timezone
from pathlib import Path
import sys
from types import SimpleNamespace

from telethon.tl import types
from telethon.tl.custom.file import File
from telethon import TelegramClient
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
