"""Disposable playback copies on one Linux filesystem shared by all app workers.

Directory flock serializes admission and eviction. A striped fill lock prevents
duplicate getFile calls. The actual stream fd owns a shared lock until WSGI
closes it, even for a range, cancelled request or a killed process.
"""
import fcntl
import hashlib
import io
import os
import re
import shutil
import stat
import time
from contextlib import contextmanager
from pathlib import Path

import gateway

ENTRY = re.compile(r"([a-f0-9]{64})\.(media|part|used)")
MIB = gateway.MIB


def telegram_only():
    return os.getenv("TELEGRAM_ONLY_STORAGE", "false").lower() == "true"


def configured(env=None):
    env = os.environ if env is None else env
    value = env.get("MEDIA_CACHE_DIR")
    if not value:
        if env.get("TELEGRAM_ONLY_STORAGE", "").lower() == "true":
            raise ValueError("Telegram-only storage requires MEDIA_CACHE_DIR")
        return None
    root = Path(value)
    if not root.is_absolute() or root == Path("/") or root.resolve() != root:
        raise ValueError("Unsafe media cache directory")
    for key in ("LOCAL_BOT_MEDIA_ROOT", "MEDIA_ROOT", "BRIDGE_ROOT", "PRIVATE_BACKUP_DIR"):
        if env.get(key):
            protected = Path(env[key]).resolve()
            if root.is_relative_to(protected) or protected.is_relative_to(root):
                raise ValueError("Overlapping media directories")
    if Path(env.get("STORY_DB", "data/store.db")).resolve().is_relative_to(root):
        raise ValueError("Cache must be separate from database")
    return Cache(root, int(env.get("MEDIA_CACHE_MAX_MB", "3072")) * MIB,
                 int(env.get("MEDIA_CACHE_MAX_FILES", "128")),
                 int(env.get("MEDIA_CACHE_TTL_SECONDS", "3600")),
                 int(env.get("MEDIA_MIN_FREE_MB", "512")) * MIB)


def _regular(info):
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.geteuid()


def _open(path, flags):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    if not _regular(os.fstat(fd)):
        os.close(fd)
        raise ValueError("Unsafe cache file")
    return os.fdopen(fd, "rb" if flags == os.O_RDONLY else "r+b")


class FillInProgress(TimeoutError):
    pass


class Cache:
    def __init__(self, root, quota, count, ttl, floor):
        if quota <= 0 or not 1 <= count <= 10000 or not 1 <= ttl <= 604800 or floor < 1:
            raise ValueError("Invalid cache policy")
        self.root = root / "tsu-cache-v1"
        self.quota, self.count, self.ttl, self.floor = quota, count, ttl, floor

    @contextmanager
    def locked(self):
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        if self.root.resolve() != self.root:
            raise ValueError("Unsafe cache path")
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise ValueError("Cache must be private to the application")
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    @contextmanager
    def gate(self, key, timeout=30):
        # Fixed namespace, independent of catalogue size. Never unlink a lock.
        with self.locked():
            lock = _open(self.root / (".gate-" + key[:2]), os.O_RDWR | os.O_CREAT)
        with lock:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise FillInProgress("Media download in progress") from None
                    time.sleep(0.05)
            yield

    def _scan(self):
        entries, markers = [], {}
        for file in self.root.iterdir():
            match = ENTRY.fullmatch(file.name)
            if not match:
                continue
            info = file.lstat()
            if not _regular(info):
                continue
            if file.suffix == ".used":
                markers[file.stem] = info.st_mtime
            else:
                entries.append((file, info))
        return entries, markers

    def _delete(self, file):
        # Only called on managed private regular files under the directory lock.
        with _open(file, os.O_RDONLY) as src:
            try:
                fcntl.flock(src, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            if not os.path.samestat(os.fstat(src.fileno()), file.lstat()):
                raise ValueError("Cache file replaced")
            file.unlink()
        return True

    def _prune(self, incoming=0):
        if incoming > self.quota:
            raise OSError("Media exceeds cache quota")
        entries, markers = self._scan()
        used = sum(info.st_size for _, info in entries)
        count = len(entries)
        now = time.time()
        def age(item):
            file, info = item
            return 0 if file.suffix == ".part" else markers.get(file.stem, info.st_mtime)
        def pressure():
            return (used + incoming > self.quota or count + bool(incoming) > self.count
                    or shutil.disk_usage(self.root).free < self.floor + incoming)
        for file, info in sorted(entries, key=age):
            if file.suffix == ".part" or age((file, info)) <= now - self.ttl or pressure():
                if self._delete(file):
                    used -= info.st_size
                    count -= 1
        for key in markers:
            if not (self.root / (key + ".media")).exists():
                self._delete(self.root / (key + ".used"))
        if incoming and pressure():
            raise OSError("Media storage busy or below reserve")

    def clean(self):
        with self.locked():
            self._prune()

    def usage(self):
        with self.locked():
            entries, _ = self._scan()
            return sum(info.st_size for _, info in entries), len(entries)

    def _touch(self, key):
        with _open(self.root / (key + ".used"), os.O_RDWR | os.O_CREAT) as marker:
            os.utime(marker.fileno())

    def _hit(self, final, key):
        with self.locked():
            try:
                source = _open(final, os.O_RDONLY)
            except FileNotFoundError:
                return None
            try:
                stamp = final.with_suffix(".used").lstat()
                if not _regular(stamp):
                    raise ValueError("Unsafe cache marker")
                expired = stamp.st_mtime <= time.time() - self.ttl
            except FileNotFoundError:
                expired = True
            except BaseException:
                source.close()
                raise
            if expired:
                source.close()
                if self._delete(final):
                    return None
                source = _open(final, os.O_RDONLY)
            fcntl.flock(source, fcntl.LOCK_SH)
        try:
            if not 0 < os.fstat(source.fileno()).st_size <= min(self.quota, gateway.limit()):
                raise ValueError("Invalid cache size")
            if gateway.digest(final) != key:
                raise ValueError("Invalid checksum")
            with self.locked():
                self._touch(key)
            return source
        except ValueError:
            source.close()
            with self.locked():
                if final.exists() and not self._delete(final):
                    raise OSError("Invalid media in use")
            return None
        except BaseException:
            source.close()
            raise

    def acquire(self, key, fetch):
        if not re.fullmatch("[a-f0-9]{64}", key):
            raise ValueError("Invalid media digest")
        final = self.root / (key + ".media")
        part = final.with_suffix(".part")
        with self.gate(key):
            source = self._hit(final, key)
            if source:
                return source
            data = fetch()
            with (data.open("rb") if isinstance(data, Path) else io.BytesIO(data)) as src:
                size = os.fstat(src.fileno()).st_size if isinstance(data, Path) else len(data)
                if not 0 < size <= gateway.limit():
                    raise ValueError("Invalid media size")
                with self.locked():
                    self._prune(size)
                    out = _open(part, os.O_CREAT | os.O_EXCL | os.O_RDWR)
                    # Reserve bytes before another process can admit a second fill.
                    try:
                        fcntl.flock(out, fcntl.LOCK_EX)
                        os.posix_fallocate(out.fileno(), 0, size)
                        if shutil.disk_usage(self.root).free < self.floor:
                            raise OSError("Insufficient disk reserve")
                    except BaseException:
                        out.close()
                        self._delete(part)
                        raise
                try:
                    digest = hashlib.sha256()
                    remaining = size
                    while remaining:
                        block = src.read(min(MIB, remaining))
                        if not block:
                            raise ValueError("Truncated media")
                        digest.update(block)
                        out.write(block)
                        remaining -= len(block)
                    if src.read(1) or digest.hexdigest() != key:
                        raise ValueError("Vault checksum mismatch")
                    out.flush()
                    os.fsync(out.fileno())
                    with self.locked():
                        self._touch(key)
                        os.replace(part, final)
                        fcntl.flock(out, fcntl.LOCK_SH)
                        out.seek(0)
                    return out
                except BaseException:
                    with self.locked():
                        out.close()
                        if part.exists():
                            self._delete(part)
                    raise


def playback(key, fetch):
    cache = configured()
    if cache:
        return cache.acquire(key, fetch)
    return gateway.verified(fetch(), key)
