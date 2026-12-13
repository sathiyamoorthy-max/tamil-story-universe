import gateway
"""Owner-only intake of lawfully delivered, unprotected media. No upstream account access."""
import re,time
from chat_protection import owner_chat
from owner_controls import owner,audit,row as controls
from telegram_vault import config,story_routes,norm,parse,LIMIT

def init_intake(db):
    db.execute("""CREATE TABLE IF NOT EXISTS owner_media_intake(
        chat TEXT NOT NULL,message INTEGER NOT NULL,story_id TEXT NOT NULL REFERENCES stories(id),
        number INTEGER NOT NULL,destination TEXT NOT NULL,PRIMARY KEY(chat,message))""")

def series_target(db,sid):
    common,_=config()
    if not common:raise ValueError("Enable Telegram storage first.")
    story=db.execute("SELECT title,licensed FROM stories WHERE id=?",(sid,)).fetchone()
    if not story or not story[1] or not db.execute("SELECT 1 FROM series_rights WHERE story_id=?",(sid,)).fetchone():
        raise ValueError("Record and confirm distribution rights first.")
    if controls(db,sid)["archived"]:raise ValueError("Restore the series before importing.")
    target=story_routes(common,db).get(sid)
    from miniapp_mode import bot_only
    if not target and bot_only() and db.execute(
            "SELECT 1 FROM managed_vault_routes WHERE story_id=? AND chat=''",(sid,)).fetchone():
        target=common
    if not target:raise ValueError("Choose a private storage channel under Set storage first.")
    return story[0],target

def resolve(db,queued):
    entry=db.execute("SELECT story_id,number,destination FROM owner_media_intake WHERE chat=? AND message=?",(queued["chat"],queued["message"])).fetchone()
    if not entry:return None
    sid,n,target=entry
    if not owner_chat(queued["chat"]) or queued["protected"]:raise ValueError("Owner intake not authorized")
    title,current=series_target(db,sid)
    if current!=target:raise ValueError("Storage changed since intake; review required")
    return sid,n

def queue(db,uid,sid,m,*,source=None):
    owner(uid)
    if m.get("chat",{}).get("type")!="private" or m["chat"].get("id")!=uid or m.get("from",{}).get("id")!=uid:
        raise ValueError("Owner private chat only.")
    if m.get("has_protected_content") or m["chat"].get("has_protected_content"):
        raise ValueError("Protected media cannot be imported.")
    title,target=series_target(db,sid)
    origin=m.get("forward_origin") or {}
    channel=str((origin.get("chat") or m.get("forward_from_chat") or {}).get("id",""))
    if channel and db.execute("SELECT 1 FROM dealer_sources WHERE chat=?",(channel,)).fetchone() and source!=channel:
        raise ValueError("Open the registered source in Integration Centre before importing this delivery.")
    if source and channel and channel!=source:raise ValueError("Forwarded source does not match the selection.")
    media=m.get("audio") or m.get("video") or m.get("document") or {}
    if not media.get("file_id") or not media.get("file_unique_id"):raise ValueError("Send an audio or video file.")
    size=media.get("file_size",0)
    if type(size)!=int or size<0 or size>gateway.limit():raise ValueError("File exceeds the configured Bot API limit.")
    kind="video" if m.get("video") or str(media.get("mime_type","")).startswith("video/") or str(media.get("file_name","")).lower().endswith(".mp4") else "audio"
    if not m.get("audio") and not m.get("video") and not str(media.get("mime_type","")).startswith(("audio/","video/")) and not str(media.get("file_name","")).lower().endswith((".mp3",".m4a",".mp4")):
        raise ValueError("MP3, M4A or MP4 required.")
    aliases={title:sid}
    aliases.update({r[0]:sid for r in db.execute("SELECT alias FROM story_title_aliases WHERE story_id=?",(sid,))})
    caption=m.get("caption") or ""
    if caption:
        try:_,n=parse(caption,aliases)
        except ValueError:
            match=re.fullmatch(r"(?:(?:episode|ep\.?|எபிசோடு|அத்தியாயம்)\s*[:#-]?\s*)?(\d{1,6})",norm(caption))
            if not match:raise ValueError("Use exact story name + Episode number, or Episode number only for selected series.") from None
            n=int(match[1])
    else:
        performer=media.get("performer","")
        label=media.get("title","")
        if norm(performer) not in {norm(a) for a in aliases}:raise ValueError("Missing matching story metadata. Send with caption: Episode 1")
        match=re.fullmatch(r"(?:episode|ep\.?)\s*[:#-]?\s*(\d{1,6})(?:\s*[-–:]\s*.+)?",norm(label))
        if not match:raise ValueError("Missing explicit episode number. Send with caption: Episode 1")
        n=int(match[1])
    if not 1<=n<=1000000:raise ValueError("Invalid episode number.")
    if m.get("audio") and media.get("performer") and norm(media["performer"]) not in {norm(a) for a in aliases}:
        raise ValueError("Audio story metadata does not match the selected series.")
    chat=str(uid);mid=m["message_id"]
    with db:
        db.execute("BEGIN IMMEDIATE")
        import provider_hub
        if source:provider_hub.authorize(db,uid,source,sid)
        old=db.execute("SELECT story_id,number FROM owner_media_intake WHERE chat=? AND message=?",(chat,mid)).fetchone()
        if old:
            if tuple(old)!=(sid,n) or provider_hub.source_of(db,chat,mid)!=(source or chat):raise ValueError("Message already queued for a different episode.")
            return n,False
        db.execute("INSERT INTO owner_media_intake VALUES(?,?,?,?,?)",(chat,mid,sid,n,target))
        db.execute("INSERT INTO telegram_inbox(chat,message,caption,file_id,file_unique,size,protected) VALUES(?,?,?,?,?,?,0)",(chat,mid,f"{title} - Episode {n}",media["file_id"],media["file_unique_id"],size))
        db.execute("INSERT INTO vault_media_kind VALUES(?,?,?)",(chat,mid,kind))
        if source:db.execute("INSERT INTO provider_uploads VALUES(?,?,?)",(chat,mid,source))
        audit(db,uid,"owner_media_queue",sid,{"episode":n,"kind":kind,"message":mid})
    return n,True

def auto_series(db,m):
    """Resolve a fully identified owner-delivered episode without an upload session."""
    aliases={}
    def add(label,sid):
        key=norm(label)
        aliases.setdefault(key,set()).add(sid)
    for sid,title in db.execute("SELECT id,title FROM stories"):
        add(title,sid)
    for sid,label in db.execute("SELECT story_id,alias FROM story_title_aliases"):
        add(label,sid)
    media=m.get("audio") or m.get("video") or m.get("document") or {}
    caption=m.get("caption") or ""
    if caption:
        candidates=set()
        for label,ids in aliases.items():
            for sid in ids:
                try:
                    parse(caption,{label:sid})
                except ValueError:
                    continue
                candidates.add(sid)
    else:
        performer=media.get("performer") or ""
        candidates=aliases.get(norm(performer),set())
    if len(candidates)!=1:
        raise ValueError("Story unclear. Use exact story name + Episode number, or select Import files.")
    return next(iter(candidates))

def handle(db,uid,m,call):
    if not any(m.get(k) for k in ("audio","video","document")) or not owner_chat(uid):return False
    state=db.execute("""SELECT story_id,action,expires FROM native_menu_state
        WHERE user_id=? AND (action='ownerupload' OR action LIKE 'provider:%')""",(uid,)).fetchone()
    try:
        if state and state[2]<=time.time():raise ValueError("Selection expired. Reopen the source or cancel.")
        sid=state[0] if state else auto_series(db,m)
        source=state[1].split(":",1)[1] if state and state[1].startswith("provider:") else None
        n,new=queue(db,uid,sid,m,source=source)
        title=db.execute("SELECT title FROM stories WHERE id=?",(sid,)).fetchone()[0]
        call("sendMessage",chat_id=uid,text=f"{title} - Episode {n}: "+("queued for verification and private storage." if new else "already queued.")+" Check Storage & Imports for status. /cancel to finish.")
    except ValueError as exc:
        call("sendMessage",chat_id=uid,text=str(exc))
    return True
