"""Private Telegram video assets, separate numbering from audio."""
import io,hashlib,os,json,subprocess,tempfile,re
def init_video(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS video_assets(story_id TEXT REFERENCES stories(id),number INTEGER CHECK(number>0),digest TEXT UNIQUE NOT NULL,file_id TEXT NOT NULL,file_unique TEXT UNIQUE NOT NULL,vault_chat TEXT NOT NULL,vault_message INTEGER NOT NULL,PRIMARY KEY(story_id,number));
    CREATE TABLE IF NOT EXISTS vault_media_kind(chat TEXT,message INTEGER,kind TEXT NOT NULL CHECK(kind IN ('audio','video')),PRIMARY KEY(chat,message));
    CREATE TABLE IF NOT EXISTS vault_audio_format(story_id TEXT,number INTEGER,mime TEXT NOT NULL CHECK(mime IN ('audio/mpeg','audio/mp4')),PRIMARY KEY(story_id,number));
    """)
def media_probe(data,kind):
    from telegram_vault import LIMIT
    if not data or len(data)>LIMIT:raise ValueError("Invalid media size")
    # Temporary file supports MP4 containers whose index is at the end.
    with tempfile.NamedTemporaryFile() as f:
        f.write(data);f.flush()
        raw=subprocess.check_output(["ffprobe","-v","error","-show_entries","format=format_name:stream=codec_name,codec_type","-of","json",f.name],timeout=40)
        obj=json.loads(raw);streams=obj.get("streams",[]);fmt=obj.get("format",{}).get("format_name","").split(",")
        aud=[s for s in streams if s.get("codec_type")=="audio"]
        vid=[s for s in streams if s.get("codec_type")=="video"]
        if kind=="video":
            if "mp4" not in fmt or len(vid)!=1 or vid[0].get("codec_name")!="h264" or any(x.get("codec_name")!="aac" for x in aud):raise ValueError("H264/AAC MP4 required")
            subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-i",f.name,"-map","0:v:0","-map","0:a?","-f","null","-"],capture_output=True,check=True,timeout=120)
            return hashlib.sha256(data).hexdigest(),"video/mp4",None
        if vid or len(aud)!=1:raise ValueError("Audio-only file required")
        if "mp3" in fmt and aud[0]["codec_name"]=="mp3":mime="audio/mpeg"
        elif "mp4" in fmt and aud[0]["codec_name"]=="aac":mime="audio/mp4"
        else:raise ValueError("MP3 or AAC M4A required")
        result=subprocess.check_output(["ffmpeg","-nostdin","-v","error","-xerror","-i",f.name,"-map","0:a:0","-ac","1","-ar","16000","-f","hash","-hash","sha256","-"],timeout=90)
        fp=result.decode().strip().split("=")[-1]
        if not re.fullmatch("[a-f0-9]{64}",fp):raise ValueError("Invalid audio fingerprint")
        return hashlib.sha256(data).hexdigest(),mime,fp
def ingest(db,row,call,download,probe=media_probe):
    from telegram_vault import config,source_config,parse_source,storage_target,update,LIMIT
    from owner_media_intake import resolve
    owned=resolve(db,row)
    common,_=config();entry=source_config(row["chat"],db) if not owned else None
    if not common or (not owned and not entry):raise ValueError("Source not approved")
    if row["size"]>LIMIT:raise ValueError("File exceeds cloud limit")
    sid,n=owned or parse_source(row["caption"],entry["aliases"],row["chat"],common,db)
    vault=storage_target(common,sid,row["chat"],db)
    if row["protected"] and row["chat"]!=vault:raise ValueError("Protected external source; request publisher delivery")
    if not db.execute("SELECT 1 FROM stories WHERE id=? AND licensed=1",(sid,)).fetchone():raise ValueError("Story not licensed")
    from intake_ops import defer
    if defer(db,row,sid):return
    old=db.execute("SELECT story_id,number FROM video_assets WHERE file_unique=?",(row["file_unique"],)).fetchone()
    if old and tuple(old)==(sid,n):update(db,row,"duplicate");return
    if old or db.execute("SELECT 1 FROM video_assets WHERE story_id=? AND number=?",(sid,n)).fetchone():raise ValueError("Video conflict")
    data=download(row["file_id"]);sha,mime,_=probe(data,"video")
    if mime!="video/mp4" or db.execute("SELECT 1 FROM video_assets WHERE digest=?",(sha,)).fetchone():raise ValueError("Duplicate or invalid video")
    if defer(db,row,sid):return
    update(db,row,"copying")
    mid=row["message"]
    if row["chat"]!=vault:mid=call("copyMessage",chat_id=vault,from_chat_id=row["chat"],message_id=mid,protect_content=True,**({"caption":row["caption"]} if owned else {}))["message_id"]
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO video_assets VALUES(?,?,?,?,?,?,?)",(sid,n,sha,row["file_id"],row["file_unique"],vault,mid))
        db.execute("UPDATE telegram_inbox SET state='stored',reason='' WHERE chat=? AND message=?",(row["chat"],row["message"]))
def playback(db,sid,n):
    from telegram_vault import config,story_routes,fetch_audio
    common,_=config()
    if not common:raise ValueError("Vault disabled")
    row=db.execute("SELECT * FROM video_assets WHERE story_id=? AND number=?",(sid,n)).fetchone()
    from media_controls import historical_route,visible
    if not row or not historical_route(db,sid,row["vault_chat"],common) or not visible(db,sid,"video",n):raise ValueError("Video unavailable")
    data=fetch_audio(row["file_id"])
    if hashlib.sha256(data).hexdigest()!=row["digest"]:raise ValueError("Video checksum mismatch")
    return io.BytesIO(data)
