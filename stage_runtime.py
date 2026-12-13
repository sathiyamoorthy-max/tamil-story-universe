"""Checks and database transfer inside the isolated staging image."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import time

MIB = 1024**2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_db(path):
    """Accept a self-contained staging snapshot, without modifying it."""
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
        require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and
                db.execute("PRAGMA foreign_key_check").fetchone() is None, "Database check failed")
        require(not db.execute("SELECT 1 FROM episodes WHERE path <> 'telegram:' || digest LIMIT 1").fetchone(),
                "Unexpected local media")
        for table in ("telegram_audio", "video_assets", "grants", "stories"):
            db.execute("SELECT 1 FROM "+table+" LIMIT 1")


def transfer(action, data, stream):
    """Use only in an isolated one-shot container, with no credentials or network."""
    database = data / "store.db"
    if action == "snapshot":
        require(database.is_file() and not database.is_symlink(), "Database missing")
        require(shutil.disk_usage(data).free > database.stat().st_size + 512*MIB, "No snapshot space")
        with tempfile.TemporaryDirectory(dir=data) as tmp:
            dest = Path(tmp)/"snapshot.db"
            with closing(sqlite3.connect(database.as_uri()+"?mode=ro", uri=True, timeout=15)) as db, \
                    closing(sqlite3.connect(dest)) as target:
                db.backup(target, pages=256)
                target.execute("PRAGMA journal_mode=DELETE")
            verify_db(dest)
            with dest.open("rb") as source:
                shutil.copyfileobj(source, stream, MIB)
    elif action == "restore":
        require(not any(data.glob("store.db*")), "Refusing to overwrite a database")
        with tempfile.TemporaryDirectory(dir=data) as tmp:
            source = Path(tmp)/"copy.db"
            with source.open("xb") as output:
                shutil.copyfileobj(stream, output, MIB)
                output.flush()
                os.fsync(output.fileno())
            verify_db(source)
            os.link(source, database)
    else:
        raise ValueError("Unknown database operation")


def check_mounts():
    import gateway
    import media_cache
    import preflight
    ready = preflight.checks(os.environ)
    require(ready["telegram_only_storage"] and ready["storage_policy_consistent"] and
            ready["media_cache_ready"] and ready["ffprobe_present"] and ready["ffmpeg_present"] and
            ready["web_secret"] and ready["owner_id_present"], "Incomplete storage configuration")
    require(gateway.base() == "http://telegram-bot-api:8081" and
            all(os.getenv(flag, "false") == "false" for flag in (
                "LIVE_PAYMENTS_ENABLED", "STARS_REFUNDS_ENABLED", "MANUAL_UPI_ENABLED",
                "MANUAL_UPI_TESTED", "WEB_CHECKOUT_ENABLED", "WEB_RECONCILE_ENABLED",
                "BRIDGE_ENABLED", "STUDIO_ENABLED", "AUTHORIZED_SOURCE_ENABLED",
                "AUTO_MARKETING_ENABLED", "CAMPAIGNS_ENABLED")), "Unsafe staging switches")
    require(len({os.stat(p).st_dev for p in ("/tg-files", "/playback", "/data")}) == 3,
            "Expected independent filesystems")
    require(os.statvfs("/tg-files").f_flag & os.ST_RDONLY, "Writable API mount")
    for path, field in (("/tg-files", "STAGE_FILES_MIB"), ("/playback", "STAGE_PLAYBACK_MIB")):
        require(shutil.disk_usage(path).total == int(os.environ[field])*MIB, "Wrong mount size")
    cache = media_cache.configured()
    require(cache.quota + cache.floor <= shutil.disk_usage("/playback").total, "Overcommitted playback")
    cache.clean()


def check_bot(call, username, channel):
    from media_controls import verify_private
    bot = call("getMe")
    require(bot.get("is_bot") and bot.get("username", "").casefold() == username.casefold()
            and str(bot.get("id")) == os.environ["TELEGRAM_BOT_TOKEN"].split(":")[0],
            "Unexpected test bot identity")
    require(call("getWebhookInfo").get("url") == "", "A webhook is configured, polling refused")
    verify_private(channel, call)


def check():
    import telegram_vault
    check_mounts()
    for attempt in range(6):
        try:
            check_bot(telegram_vault.api, os.environ["STAGE_TEST_BOT"], os.environ["TELEGRAM_VAULT_CHAT_ID"])
            break
        except (ConnectionError, OSError):
            if attempt == 5:
                raise
            time.sleep(3)
    print(json.dumps({"mounts": "ok", "bot_identity": "ok", "private_vault": "ok", "payments": "off"}))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        command, = sys.argv[1:]
        if command == "check":
            check()
        else:
            transfer(command, Path("/data"), sys.stdout.buffer if command == "snapshot" else sys.stdin.buffer)
    except Exception as exc:
        # Never include exception text from a Telegram request, URLs or paths.
        if sys.argv[1:] in (["snapshot"], ["restore"]):
            raise SystemExit("Staging database transfer refused. Check integrity, free space and empty target.") from None
        raise SystemExit(f"Staging preflight failed ({type(exc).__name__}). "
                         "Check storage, bot identity, webhook, private channel and posting rights.") from None
