"""Owner-only exception to protected Telegram chat messages.
Archive/channel protection and customer access checks remain independent.
"""
import re
from business_controls import bootstrap

def owner_chat(chat):
    owner,_=bootstrap()
    if owner is None:return False
    if type(chat)==int:return chat==owner
    if isinstance(chat,str) and re.fullmatch(r"[1-9][0-9]{0,15}",chat):return int(chat)==owner
    return False

def protect_for(chat):
    return not owner_chat(chat)

def outgoing(method,data):
    # Only private-owner messages; never change protection for vault copies,
    # channel posts, other recipients or future native audio/video downloads.
    if method in ("sendMessage","sendPhoto") and owner_chat(data.get("chat_id")) and "protect_content" in data:
        return dict(data,protect_content=False)
    return data
