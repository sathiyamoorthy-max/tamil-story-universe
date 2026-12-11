"""Optional Mini App: chat-only mode never exposes media attachments."""
import os
from urllib.parse import urlsplit
def miniapp_url():
    raw=os.getenv("MINIAPP_URL","").strip()
    try:
        u=urlsplit(raw)
        return raw if u.scheme=="https" and u.hostname and not u.username and not u.password else None
    except ValueError:return None
