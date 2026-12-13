"""Explicit native delivery never silently follows a broken Mini App URL."""
import os
from urllib.parse import urlsplit
def bot_only(env=None):
    env = os.environ if env is None else env
    mode = env.get("TSU_RELEASE_MODE","optional")
    if mode not in ("optional","web","bot-only"):
        raise ValueError("Unknown TSU_RELEASE_MODE")
    return mode=="bot-only"


def miniapp_url():
    if bot_only():
        return None
    raw=os.getenv("MINIAPP_URL","").strip()
    try:
        u=urlsplit(raw)
        return raw if u.scheme=="https" and u.hostname and not u.username and not u.password else None
    except ValueError:return None
