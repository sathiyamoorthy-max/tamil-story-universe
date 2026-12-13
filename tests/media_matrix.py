"""Loopback Bot API contract test. No Telegram login, uploads, or live payments.

Real files with short H.264 or AAC tracks and an ISO BMFF free box. This tests
transfer sizes, not the cost of decoding a two-hour film. Full run uses up to
2,000 MiB each for a generated source and the cache. Set TSU_MATRIX_SOURCE
to another scratch filesystem if necessary. --small is suitable for CI.
"""
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gateway
import media_cache
import stage_probe
import telegram_vault


def generate(path, size, video, index):
    options = (["testsrc2=size=160x120:duration=1", "-c:v", "libx264"] if video else
               [f"sine=frequency={400+index}:duration=1", "-c:a", "aac"])
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", *options, "-threads", "1",
                    "-movflags", "faststart", str(path)], check=True)
    left = size - path.stat().st_size
    block = bytes([index]) * gateway.MIB
    with path.open("ab") as output:
        output.write(struct.pack(">I4s", left, b"free"))
        left -= 8
        while left:
            written = output.write(block[:left])
            left -= written
    assert path.stat().st_size == size


class LocalAPI(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        assert self.path == "/bot123:fixture/getFile"
        params = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert params == {"file_id": self.server.item}
        self.server.downloads += 1
        path = self.server.source
        body = json.dumps({"ok": True, "result": {"file_path": str(path),
                                                 "file_size": path.stat().st_size}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def run(root, originals, server):
    os.environ.update(APP_SECRET="x"*64, STORY_DB=str(root/"test.db"), MEDIA_ROOT=str(root/"media"),
                      MEDIA_CACHE_DIR=str(root/"cache"), MEDIA_CACHE_MAX_MB="2000",
                      MEDIA_CACHE_MAX_FILES="1", MEDIA_MIN_FREE_MB="64", TELEGRAM_ONLY_STORAGE="true",
                      LOCAL_BOT_API_URL=f"http://127.0.0.1:{server.server_port}", LOCAL_BOT_MAX_MB="2000",
                      TELEGRAM_BOT_TOKEN="123:fixture", LOCAL_BOT_MEDIA_ROOT=str(originals),
                      TELEGRAM_VAULT_ENABLED="true", TELEGRAM_VAULT_CHAT_ID="-1001",
                      ONE_SESSION_ENABLED="false", TELEGRAM_STORY_CHANNELS_JSON="{}",
                      MANUAL_UPI_ENABLED="false", LIVE_PAYMENTS_ENABLED="false", WEB_CHECKOUT_ENABLED="false")
    if "--lite" in sys.argv:
        os.environ.update(MEDIA_CACHE_MAX_MB="256", MEDIA_MIN_FREE_MB="48", MEDIA_CACHE_MAX_FILES="12",
                          MEDIA_CACHE_TTL_SECONDS="600", LOCAL_BOT_MAX_MB="200", MEDIA_DECODE_THREADS="1")
    import app
    with closing(app.db()) as db, db:
        sid = db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
        db.execute("UPDATE stories SET licensed=1 WHERE id=?", (sid,))
        db.execute("INSERT INTO grants(user_id,story_id,charge) VALUES(11,?,'test')", (sid,))
    os.environ["TELEGRAM_VAULT_SOURCES_JSON"] = json.dumps({
        "-1001": {"rights_reference": "generated", "aliases": {"Sample": sid}}})
    cache = media_cache.configured()
    sizes = [2*gateway.MIB, 3*gateway.MIB] if "--small" in sys.argv else [
        mb * 1000000 for mb in (100, 200, 500, 1000, 2000) for _ in ("audio", "video")
    ] + [1024 * gateway.MIB] * 2 + [2000 * gateway.MIB] * 2
    if "--lite" in sys.argv:
        sizes = [100000000, 100000000, 200000000, 200000000]
    for index, size in enumerate(sizes, 1):
        video = index % 2 == 0
        media = "video" if video else "audio"
        url = f"/{'watch' if video else 'listen'}/{sid}/{index}"
        path = originals / "123:fixture" / ("videos/item.mp4" if video else "music/item.m4a")
        path.parent.mkdir(parents=True, exist_ok=True)
        generate(path, size, video, index)
        server.item, server.source, server.downloads = str(index), path, 0
        with closing(app.db()) as db:
            assert telegram_vault.enqueue(db, {"chat": {"id": -1001}, "message_id": index,
                "has_protected_content": True, "caption": f"Sample episode {index}",
                media: {"file_id": server.item, "file_unique_id": f"unique{index}", "file_size": size}})
            telegram_vault.tick(db)
            state = db.execute("SELECT state,reason FROM telegram_inbox WHERE message=?", (index,)).fetchone()
            assert state["state"] == "stored", tuple(state)
        assert server.downloads == 1
        with app.app.test_client() as client:
            assert client.get(url).status_code == 401

        def request(start):
            with app.app.test_client() as client:
                with client.session_transaction() as session:
                    session.update(uid=11, method="telegram", until=4102444800)
                with client.get(url, headers={"Range": f"bytes={start}-{start+4095}"}) as r:
                    assert r.status_code == 206, r.status_code
                    assert r.headers["Content-Range"] == f"bytes {start}-{start+4095}/{size}"
                    assert "fixture" not in str(r.headers)
                    with path.open("rb") as f:
                        f.seek(start)
                        assert r.data == f.read(4096)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(request, [0, size//2, size-4096, 2048]))
        assert server.downloads == 2, server.downloads
        assert cache.usage() == (size, 1)
        with closing(app.db()) as db, db:
            db.execute("UPDATE grants SET revoked=1")
        with app.app.test_client() as client:
            with client.session_transaction() as session:
                session.update(uid=11, method="telegram", until=4102444800)
            assert client.get(url).status_code == 403
        with closing(app.db()) as db, db:
            db.execute("UPDATE grants SET revoked=0")
        marker = next(cache.root.glob("*.used"))
        os.utime(marker, (1, 1))
        cache.clean()
        assert cache.usage() == (0, 0)
        with path.open("rb") as source:
            assert hashlib.file_digest(source, "sha256").hexdigest() == marker.stem
        with closing(app.db()) as db:
            assert stage_probe.check(db, sid, media, index, size)["sha256_match"]
        assert server.downloads == 3
        print(media, size, "bytes verified, 4 ranges, 1 playback getFile, 401/403, original intact", flush=True)
        path.unlink()  # Generated fixture owned solely by this test.
    if "--lite" in sys.argv:
        with closing(app.db()) as db:
            assert telegram_vault.enqueue(db, {"chat":{"id":-1001}, "message_id":99,
                "caption":"Sample episode 99", "video":{"file_id":"oversize",
                "file_unique_id":"oversize", "file_size":500000000}})
            telegram_vault.tick(db)
            assert db.execute("SELECT state FROM telegram_inbox WHERE message=99").fetchone()[0]=="review"
            assert server.downloads == 3
        print("500 MB held before getFile")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory(
            dir=os.getenv("TSU_MATRIX_SOURCE")) as files, ThreadingHTTPServer(("127.0.0.1", 0), LocalAPI) as http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            run(Path(folder), Path(files), http)
        finally:
            http.shutdown()
