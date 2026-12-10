"""Private, entitled video assets, with separate numbering from audio."""
import io,hashlib,os
def init_video(db):
    db.execute("""CREATE TABLE IF NOT EXISTS video_assets(story_id TEXT REFERENCES stories(id),number INTEGER CHECK(number>0),digest TEXT UNIQUE NOT NULL,file_id TEXT NOT NULL,file_unique TEXT UNIQUE NOT NULL,vault_chat TEXT NOT NULL,vault_message INTEGER NOT NULL,PRIMARY KEY(story_id,number))""")
def playback(db,sid,n):
    from telegram_vault import config,story_routes,fetch_audio
    common,_=config()
    if not common:raise ValueError("Vault disabled")
    row=db.execute("SELECT * FROM video_assets WHERE story_id=? AND number=?",(sid,n)).fetchone()
    if not row or row["vault_chat"] not in (common,story_routes(common).get(sid)):raise ValueError("Video unavailable")
    data=fetch_audio(row["file_id"])
    if hashlib.sha256(data).hexdigest()!=row["digest"]:raise ValueError("Video checksum mismatch")
    return io.BytesIO(data)
