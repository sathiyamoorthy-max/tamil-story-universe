import gateway
"""Private Telegram video assets, separate numbering from audio."""
import io,hashlib,json,os,subprocess,tempfile,re
def init_video(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS video_assets(story_id TEXT REFERENCES stories(id),number INTEGER CHECK(number>0),digest TEXT UNIQUE NOT NULL,file_id TEXT NOT NULL,file_unique TEXT UNIQUE NOT NULL,vault_chat TEXT NOT NULL,vault_message INTEGER NOT NULL,PRIMARY KEY(story_id,number));
    CREATE TABLE IF NOT EXISTS vault_media_kind(chat TEXT,message INTEGER,kind TEXT NOT NULL CHECK(kind IN ('audio','video')),PRIMARY KEY(chat,message));
    CREATE TABLE IF NOT EXISTS vault_audio_format(story_id TEXT,number INTEGER,mime TEXT NOT NULL CHECK(mime IN ('audio/mpeg','audio/mp4')),PRIMARY KEY(story_id,number));
    """)
def media_probe(data,kind):
    from pathlib import Path
    if isinstance(data,Path):
        if not 0<data.stat().st_size<=gateway.limit(): raise ValueError("Invalid media size")
        with data.open("rb") as f:header=f.read(12)
        before=gateway.signature(data)
        result=probe_file(data,kind,header)
        if before!=gateway.signature(data):raise ValueError("Media changed")
        return result
    if not data or len(data)>20*gateway.MIB:raise ValueError("Invalid media size")
    with tempfile.TemporaryFile() as f:
        f.write(data);f.flush()
        return probe_file(Path(f"/proc/self/fd/{f.fileno()}"),kind,data[:12],(f.fileno(),))

def probe_file(path,kind,header,pass_fds=()):
    timeout=max(120, min(3600, path.stat().st_size // gateway.MIB * 2))
    timeout=max(timeout, int(os.getenv("MEDIA_DECODE_TIMEOUT","0")))
    if timeout>3600:raise ValueError("Invalid media timeout")
    if kind not in ("audio","video"):raise ValueError("Invalid media type")
    mp4=header[4:8]==b"ftyp"
    demuxer="mov" if mp4 else "mp3"
    if kind=="video" and not mp4:raise ValueError("Expected MP4 container")
    input_options=["-protocol_whitelist","file","-f",demuxer]
    if os.getenv("MEDIA_DECODE_THREADS")=="1":
        input_options.extend(["-threads","1"])
    raw=subprocess.check_output(["ffprobe","-v","error",*input_options,"-show_entries","format=format_name,duration:stream=codec_name,codec_type","-of","json",str(path)],timeout=40,pass_fds=pass_fds,stderr=subprocess.PIPE)
    obj=json.loads(raw);streams=obj.get("streams",[]);fmt=obj.get("format",{}).get("format_name","").split(",")
    if not 0<float(obj["format"].get("duration",0))<24*3600:raise ValueError("Invalid media duration")
    aud=[s for s in streams if s.get("codec_type")=="audio"]
    vid=[s for s in streams if s.get("codec_type")=="video"]
    if kind=="video":
        if "mp4" not in fmt or len(vid)!=1 or vid[0].get("codec_name")!="h264" or any(x.get("codec_name")!="aac" for x in aud):raise ValueError("H264/AAC MP4 required")
        if len(aud)>1:raise ValueError("At most one audio track is supported")
        check=["-abort_on","empty_output_stream","-map","0:v:0","-map","0:a?","-f","null","-"]
        subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror",*input_options,"-i",str(path),*check],capture_output=True,check=True,timeout=timeout,pass_fds=pass_fds)
        return gateway.digest(path),"video/mp4",None
    if vid or len(aud)!=1:raise ValueError("Audio-only file required")
    if "mp3" in fmt and aud[0]["codec_name"]=="mp3":mime="audio/mpeg"
    elif "mp4" in fmt and aud[0]["codec_name"]=="aac":mime="audio/mp4"
    else:raise ValueError("MP3 or AAC M4A required")
    result=subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror",*input_options,"-i",str(path),"-map","0:a:0","-ac","1","-ar","16000","-f","hash","-hash","sha256","-"],capture_output=True,check=True,timeout=timeout,pass_fds=pass_fds).stdout
    fp=result.decode().strip().split("=")[-1]
    if not re.fullmatch("[a-f0-9]{64}",fp) or fp==hashlib.sha256(b"").hexdigest():raise ValueError("Invalid audio fingerprint")
    return gateway.digest(path),mime,fp
def ingest(db,row,call,download,probe=media_probe):
    from telegram_vault import resolve_import,copy_into_vault,index_copy,update
    from intake_ops import defer
    route=resolve_import(db,row)
    sid,n,vault,_=route
    if defer(db,row,sid):return
    old=db.execute("SELECT story_id,number FROM video_assets WHERE file_unique=?",(row["file_unique"],)).fetchone()
    if old and tuple(old)==(sid,n):update(db,row,"duplicate");return
    if old or db.execute("SELECT 1 FROM video_assets WHERE story_id=? AND number=?",(sid,n)).fetchone():raise ValueError("Video conflict")
    data=download(row["file_id"]);sha,mime,_=probe(data,"video")
    if mime!="video/mp4":raise ValueError("Invalid video")
    mid=copy_into_vault(db,row,"video",route,sha,None,call)
    if mid is None:return
    with db:
        db.execute("BEGIN IMMEDIATE")
        index_copy(db,row,"video",sid,n,sha,mime,None,vault,mid)
def playback(db,sid,n):
    from telegram_vault import config,story_routes,fetch_audio
    common,_=config()
    if not common:raise ValueError("Vault disabled")
    row=db.execute("SELECT * FROM video_assets WHERE story_id=? AND number=?",(sid,n)).fetchone()
    from media_controls import historical_route,visible
    if not row or not historical_route(db,sid,row["vault_chat"],common) or not visible(db,sid,"video",n):raise ValueError("Video unavailable")
    import media_cache
    return media_cache.playback(row["digest"], lambda: fetch_audio(row["file_id"]))
