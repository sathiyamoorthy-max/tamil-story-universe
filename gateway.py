"""Optional official telegram-bot-api --local transport with a read-only media mount."""
import hashlib
import io
import os
import stat
import urllib.request
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

CLOUD = "https://api.telegram.org"
MIB = 1024 * 1024


def base():
    address = os.getenv("LOCAL_BOT_API_URL", "").rstrip("/")
    if not address:
        return CLOUD
    u = urlsplit(address)
    if (u.scheme not in ("https", "http") or not u.hostname or u.username or u.password
            or u.query or u.fragment or u.path or not u.port
            or (u.scheme == "http" and u.hostname not in ("127.0.0.1", "localhost", "telegram-bot-api"))):
        raise ValueError("Use a private Bot API origin with explicit port")
    return address


def limit():
    if base() == CLOUD:
        return 20 * MIB
    size = int(os.getenv("LOCAL_BOT_MAX_MB", "512"))
    if not 20 <= size <= 2000:
        raise ValueError("Invalid Bot API file limit")
    return size * MIB


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Bot API redirects are not permitted")


def request(req, timeout):
    handlers = [NoRedirect()]
    url=req if isinstance(req,str) else req.full_url
    if url.startswith("http://"):
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers).open(req, timeout=timeout)


def local_file(info):
    # Configure the bot-specific media directory, never a shared data root.
    directory = Path(os.environ.get("LOCAL_BOT_MEDIA_ROOT", ""))
    name = info.get("file_path")
    if not directory.is_absolute() or directory == Path("/") or not isinstance(name, str):
        raise ValueError("Configure private Bot API media mount")
    path = Path(name)
    if not path.is_absolute() or not path.is_relative_to(directory) or path.resolve(strict=True) != path:
        raise ValueError("Unsafe local media reference")
    rel = path.relative_to(directory)
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    if len(rel.parts)==3 and rel.parts[0] in (token, token.replace(":", "~")):
        rel=Path(*rel.parts[1:])
    if len(rel.parts) != 2 or rel.parts[0] not in ("music", "audio", "videos", "documents", "voice"):
        raise ValueError("Unsupported Telegram media directory")
    meta = path.stat()
    if (not stat.S_ISREG(meta.st_mode) or not 0 < meta.st_size <= limit()
            or meta.st_nlink != 1 or type(info.get("file_size",meta.st_size)) is not int
            or info.get("file_size",meta.st_size) != meta.st_size):
        raise ValueError("Invalid local file size")
    return path


def signature(path):
    s = path.stat()
    return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)


@lru_cache(maxsize=256)
def _digest(path, identity):
    with path.open("rb") as src:
        result = hashlib.file_digest(src,"sha256").hexdigest()
    if identity != signature(path):
        raise ValueError("Media changed during verification")
    return result


def digest(data):
    return _digest(data,signature(data)) if isinstance(data,Path) else hashlib.sha256(data).hexdigest()


def verified(data, expected):
    if digest(data) != expected:
        raise ValueError("Vault checksum mismatch")
    return data if isinstance(data,Path) else io.BytesIO(data)


def response(media, mime, name):
    """Serve ranges without disclosing local paths or token-bearing ETags."""
    from flask import request as incoming, send_file
    if isinstance(media,io.BytesIO):
        return send_file(media,mimetype=mime,conditional=True,download_name=name)
    source = media.open("rb") if isinstance(media, Path) else media
    try:
        size = os.fstat(source.fileno()).st_size
        reply = send_file(source, mimetype=mime, download_name=name, conditional=False, etag=False)
        reply.content_length = size
        return reply.make_conditional(incoming,accept_ranges=True,complete_length=size)
    except BaseException:
        source.close()
        raise
