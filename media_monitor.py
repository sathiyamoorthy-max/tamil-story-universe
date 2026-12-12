"""Local diagnostics and optional rate-limited Telegram owner alerts."""
import logging
import os
import shutil
import time
from contextlib import closing
from pathlib import Path

import media_cache
from gateway import MIB


def report(data_root):
    metrics, alarms = {}, []
    try:
        cache = media_cache.configured()
        percent = int(os.getenv("MEDIA_ALERT_PERCENT", "85"))
        if not 1 <= percent <= 100:
            raise ValueError("Invalid storage alert percentage")
        floor = cache.floor if cache else 512 * MIB

        def disk(label, path):
            stats = shutil.disk_usage(path)
            metrics[label + "_free_mib"] = stats.free // MIB
            metrics[label + "_used_pct"] = 100 * stats.used // max(1, stats.total)
            reserve = int(os.getenv("DATA_MIN_FREE_MB", str(floor // MIB))) * MIB if label == "data" else floor
            if reserve <= 0 or stats.free < reserve or metrics[label + "_used_pct"] >= percent:
                alarms.append(label)

        disk("data", data_root)
        if os.getenv("LOCAL_BOT_MEDIA_ROOT"):
            disk("telegram", os.environ["LOCAL_BOT_MEDIA_ROOT"])
        if cache:
            used, count = cache.usage()
            disk("cache_disk", cache.root)
            metrics.update(cache_mib=used // MIB, cache_limit_mib=cache.quota // MIB,
                           cache_entries=count, cache_entry_limit=cache.count)
            if used * 100 >= cache.quota * percent or count >= cache.count:
                alarms.append("cache_quota")
        else:
            metrics.update(cache_entries="disabled")
    except (OSError, ValueError):
        alarms.append("storage_unavailable")
    metrics["media_alert"] = ", ".join(alarms) or "ok"
    return metrics


def maintain(db, data_root, call=None, now=None):
    now = int(time.time()) if now is None else now
    try:
        cache = media_cache.configured()
        if cache:
            cache.clean()
    except (OSError, ValueError):
        logging.warning("Media cache maintenance failed")
        state = "cleanup_failed"
    else:
        state = report(data_root)["media_alert"]
    with db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT state,sent FROM media_alerts WHERE id=1").fetchone()
        if old and old[0] == state and (state == "ok" or now - old[1] < 3600):
            return
        db.execute("INSERT OR REPLACE INTO media_alerts VALUES(1,?,?)", (state, now))
    if state == "ok" and not old:
        return
    message = "TSU media storage — " + state
    logging.warning("%s", message)
    if os.getenv("MEDIA_DISK_ALERTS_ENABLED", "").lower() == "true":
        owner = os.getenv("OWNER_TELEGRAM_ID") or os.getenv("ADMIN_TELEGRAM_ID", "")
        if owner.isdigit() and int(owner) > 0:
            try:
                from telegram_vault import api
                (call or api)("sendMessage", chat_id=int(owner), text=message)
            except Exception:
                logging.warning("Storage alert delivery unconfirmed")


def run(path):
    """Independent of long-running getFile and FFmpeg operations."""
    from store import connect
    while True:
        try:
            with closing(connect(path)) as db:
                maintain(db, Path(path).parent)
        except Exception:
            logging.warning("Storage monitor unavailable")
        time.sleep(60)
