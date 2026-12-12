"""No Telegram calls. Exercise a real >20 MiB MP4, local API file boundary and range guards."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os, tempfile, sys, subprocess, statistics, time, resource
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

with tempfile.TemporaryDirectory() as root:
    os.environ.update(APP_SECRET="s"*64,STORY_DB=root+"/db",MEDIA_ROOT=root,
        LOCAL_BOT_API_URL="http://telegram-bot-api:8081",LOCAL_BOT_MEDIA_ROOT=root,
        TELEGRAM_VAULT_ENABLED="true",TELEGRAM_VAULT_CHAT_ID="-1001")
    import app,video_library,telegram_vault,remote_backup
    directory=Path(root)/"videos"
    directory.mkdir()
    path=directory/"file.mp4"
    subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=960x540:rate=25",
                    "-t","32","-c:v","libx264","-threads","2","-preset","ultrafast","-crf","0",str(path)],check=True)
    size=path.stat().st_size
    assert size>20*1024**2,size
    start=time.perf_counter()
    sha,mime,_=video_library.media_probe(path,"video")
    print(size,"bytes. Decode and SHA seconds",round(time.perf_counter()-start,3))
    with closing(app.db()) as db,db:
        sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?",(sid,))
        db.execute("INSERT INTO video_assets VALUES(?,1,?,'f','u','-1001',1)",(sid,sha))
        db.execute("INSERT INTO grants(user_id,story_id,charge) VALUES(11,?,'test')",(sid,))
        assert remote_backup.backup_remote(remote_backup.remote_rows(db),Path(root)/"backup",lambda _:path)==1
    def local(fid):
        return fetch(fid,lambda *args,**kw:{"file_path":str(path),"file_size":size})
    fetch=telegram_vault.fetch_audio
    def probe(i,expected=206):
        start=(i*987539)%(size-65536)
        with app.app.test_client() as client:
            with client.session_transaction() as sess:sess.update(uid=11,method="telegram",until=4102444800)
            now=time.perf_counter()
            with client.get(f"/watch/{sid}/1",headers={"Range":f"bytes={start}-{start+65535}"}) as r:
                assert r.status_code==expected,r.status_code
                if expected==206:
                    data=r.data
                    elapsed=(time.perf_counter()-now)*1000
                    with path.open("rb") as f:
                        f.seek(start)
                        assert data==f.read(65536)
                    return elapsed
    with patch.object(telegram_vault,"fetch_audio",local):
        with ThreadPoolExecutor(4) as pool:times=list(pool.map(probe,range(40)))
        with closing(app.db()) as db,db:db.execute("UPDATE grants SET revoked=1")
        probe(0,403)
    print("40 verified 64 KiB ranges. 4 clients. Median / p95 ms",round(statistics.median(times),2),round(sorted(times)[37],2),
          "process peak KiB",resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,"revocation 403")
