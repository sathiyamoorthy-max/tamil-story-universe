"""Opt-in read-only staging verification. Use only with a dedicated test bot."""
import argparse
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import episode_versions
import gateway
import media_cache
import media_controls
import telegram_vault


def check(db, story, kind, number, size):
    common, _ = telegram_vault.config()
    if not common or not media_cache.telegram_only() or gateway.base() == gateway.CLOUD:
        raise ValueError("Local staging vault required")
    if any(os.getenv(key, "").lower() == "true" for key in (
            "MANUAL_UPI_ENABLED", "WEB_CHECKOUT_ENABLED", "LIVE_PAYMENTS_ENABLED")):
        raise ValueError("Payments must be disabled")
    current = episode_versions.current(db, story, kind, number)
    if not current or not 0 < size <= gateway.limit():
        raise ValueError("Missing reference or invalid test size")
    if not db.execute("SELECT 1 FROM stories WHERE id=? AND licensed=1", (story,)).fetchone():
        raise ValueError("Licensed series required")
    if not media_controls.visible(db, story, kind, number) or not media_controls.historical_route(
            db, story, current["vault_chat"], common):
        raise ValueError("Unavailable archive")
    # Bypass the playback cache so a warm application copy cannot mask a bad mount.
    source = telegram_vault.fetch_audio(current["file_id"])
    if source.stat().st_size != size or gateway.digest(source) != current["digest"]:
        raise ValueError("Reference mismatch")
    return {"type": kind, "bytes": size, "sha256_match": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("story")
    parser.add_argument("kind", choices=("audio", "video"))
    parser.add_argument("episode", type=int)
    parser.add_argument("expected_bytes", type=int)
    args = parser.parse_args()
    try:
        if gateway.base() != "http://telegram-bot-api:8081" or not (
                os.statvfs(os.environ["LOCAL_BOT_MEDIA_ROOT"]).f_flag & os.ST_RDONLY):
            raise ValueError("A read-only staging mount is required")
        path = Path(os.environ["STORY_DB"]).resolve(strict=True)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            print(json.dumps(check(db, args.story, args.kind, args.episode, args.expected_bytes)))
    except Exception as exc:
        # A Telegram exception may include a URL or a token-bearing file path.
        raise SystemExit("Staging media check failed (" + type(exc).__name__ + ")") from None
