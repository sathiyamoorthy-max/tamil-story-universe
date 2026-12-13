"""Private, user-initiated Telegram delivery. Never fetch a URL or use a user-supplied file ID."""
import hashlib
import re
import time

import dealers
import media_controls
import media_passes
import release_services
import telegram_vault
from miniapp_mode import bot_only

FORMATS = {"a": "audio", "v": "video"}
SID = r"[A-Za-z0-9_-]{1,40}"


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS native_requests(
            request TEXT PRIMARY KEY, user_id INTEGER, story_id TEXT, kind TEXT, episode INTEGER,
            state TEXT NOT NULL, created INTEGER NOT NULL, message INTEGER);
        CREATE INDEX IF NOT EXISTS native_request_age ON native_requests(created);
        CREATE INDEX IF NOT EXISTS native_inbox_identity ON telegram_inbox(file_unique,file_id);
    """)


def button(text, data):
    if len(data.encode()) > 64:
        raise ValueError("Reopen the story from /library")
    return {"text": text, "callback_data": data}


def options(db, uid, sid, unlocked, audio, video):
    if not re.fullmatch(SID, sid):
        return []
    rows = []
    if unlocked:
        row = [button(label, f"eps:{fmt}:{sid}:1:1000000")
               for fmt, label, count in (("a","🎧 Audio",audio),("v","🎬 Video",video)) if count]
        if row:
            rows.append(row)
    for preview in release_services.preview_list(db, sid, uid):
        fmt, n = preview["kind"][0], preview["number"]
        rows.append([button(f"▶ {preview['kind']} · இலவச முன்பார்வை {n}",f"ep:{fmt}:{sid}:{n}")])
    return rows


def picker(db, uid, sid, fmt, first, last, call):
    from chat_library import send
    from navigation_ui import compact_rows
    from store import allowed
    if not allowed(db, uid, sid):
        raise ValueError("அணுகல் இல்லை அல்லது காலாவதியானது. /myplan")
    kind = FORMATS[fmt]
    table = "visible_audio" if kind == "audio" else "visible_video"
    numbers = [x[0] for x in db.execute(
        f"SELECT number FROM {table} WHERE story_id=? AND number BETWEEN ? AND ? ORDER BY number LIMIT 7",
        (sid, first, last))]
    rows = compact_rows([button(f"▶ Ep {n}", f"ep:{fmt}:{sid}:{n}") for n in numbers[:6]])
    if len(numbers) > 6:
        rows.append([button("அடுத்து ▶", f"eps:{fmt}:{sid}:{numbers[6]}:{last}")])
    rows.append([button("⬅ கதை", "story:"+sid),button("என் சந்தா","nav:plan")])
    text = ("ஒரு பகுதியைத் தேர்வு செய்யவும். ஒவ்வொரு முறையும் சந்தா சரிபார்க்கப்படும்."
            if numbers else "இந்த வரம்பில் பகுதிகள் இல்லை.")
    send(call,uid,kind.upper()+" · "+text,rows)


def select_range(db, uid, sid, first, last, call):
    from chat_library import send
    kinds = [fmt for fmt, kind in FORMATS.items() if db.execute(
        f"SELECT 1 FROM visible_{kind} WHERE story_id=? AND number BETWEEN ? AND ? LIMIT 1",
        (sid,first,last)).fetchone()]
    if len(kinds)==1:
        return picker(db, uid, sid, kinds[0], first, last, call)
    if not kinds:
        return send(call,uid,"இந்த வரம்பில் பகுதிகள் இல்லை.")
    send(call,uid,f"Ep {first}–{last} · வகையைத் தேர்வு செய்யவும்",
         [[button(FORMATS[fmt].upper(),f"eps:{fmt}:{sid}:{first}:{last}") for fmt in kinds]])


def authorized(db, uid, sid, kind, n):
    if not bot_only() or type(uid) is not int or uid<=0 or kind not in FORMATS.values() or not 1<=n<=1000000:
        raise ValueError("Private Telegram delivery unavailable")
    if not (media_passes.state(db,uid,sid,kind,n)["allowed"]
            or release_services.preview_allowed(db,uid,sid,kind,n)):
        raise ValueError("இந்தப் பகுதிக்கு அணுகல் இல்லை அல்லது சந்தா முடிந்தது. /myplan")
    table = ("visible_audio e JOIN telegram_audio a USING(story_id,number)"
             if kind=="audio" else "visible_video e JOIN video_assets a USING(story_id,number)")
    row = db.execute(f"""SELECT a.file_id,a.file_unique,a.vault_chat,e.digest,s.title
            FROM {table} JOIN stories s ON s.id=e.story_id JOIN series_rights r ON r.story_id=e.story_id
            WHERE s.id=? AND e.number=? AND s.licensed=1 AND length(trim(r.reference))>0""",(sid,n)).fetchone()
    common,_ = telegram_vault.config()
    if (not row or not common or not media_controls.historical_route(db,sid,row["vault_chat"],common)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,1024}",row["file_id"] or "")):
        raise ValueError("அங்கீகரிக்கப்பட்ட Telegram கோப்பு கிடைக்கவில்லை.")
    # Never re-send an item received from a protected source. No forwarding or fallback download.
    if db.execute("""SELECT 1 FROM telegram_inbox WHERE file_unique=? AND file_id=? AND protected=1""",
                  (row["file_unique"],row["file_id"])).fetchone():
        raise ValueError("Protected source. Native delivery unavailable.")
    receipt = db.execute("SELECT chat,digest FROM dealer_receipts WHERE sid=? AND kind=? AND number=?",
                         (sid,kind,n)).fetchone()
    if receipt:
        src = dealers.active(db,receipt["chat"])
        if not src or receipt["digest"]!=row["digest"] or sid not in dealers.aliases(db,src):
            raise ValueError("Dealer rights need review")
    return row


def deliver(db, uid, sid, fmt, n, query, call):
    """At most one send per callback. Uncertain delivery never triggers automatic replay."""
    kind = FORMATS[fmt]
    if not isinstance(query,str) or not 1<=len(query)<=256:
        raise ValueError("Reopen /library")
    key = hashlib.sha256(f"{uid}/{query}".encode()).hexdigest()
    with db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        db.execute("DELETE FROM native_requests WHERE created<? AND state IN ('sent','denied')",(now-172800,))
        authorized(db, uid, sid, kind, n)
        claimed = db.execute("""INSERT OR IGNORE INTO native_requests VALUES(?,?,?,?,?,'pending',?,NULL)""",
                             (key,uid,sid,kind,n,now)).rowcount
    if not claimed:
        return
    def finish(state, mid=None):
        with db:
            db.execute("UPDATE native_requests SET state=?,message=? WHERE request=?",(state,mid,key))
    try:
        row = authorized(db, uid, sid, kind, n)
    except ValueError:
        finish("denied")
        raise
    try:
        response = call("sendAudio" if kind=="audio" else "sendVideo",
                        chat_id=uid,protect_content=True,caption=f"{row['title'][:180]} · Ep {n}",
                        **{kind:row["file_id"]})
        mid = response["message_id"]
        if type(mid) is not int or mid<1 or response["chat"]["id"]!=uid:
            raise ValueError()
    except Exception as exc:
        from urllib.error import HTTPError
        if isinstance(exc,HTTPError) and exc.code==400:
            finish("rejected")
            with db:
                db.execute("INSERT OR IGNORE INTO dealer_notices(chat,event,created) VALUES(?,?,?)",
                           (sid,f"Check {kind} episode {n} file reference or format",int(time.time())))
            raise ValueError("Delivery rejected. Contact support for an archive check.") from None
        finish("uncertain")
        raise ValueError("பரிமாற்றத்தை உறுதிப்படுத்த முடியவில்லை. முதலில் உரையாடலைப் பார்க்கவும். /support") from None
    finish("sent",mid)


def callback(db, q, call):
    from chat_library import send
    from navigation_ui import edit_panel
    data = q.get("data")
    uid = q.get("from",{}).get("id")
    chat = q.get("message",{}).get("chat",{})
    if not (isinstance(data,str) and data.startswith(("ep:","eps:"))):
        return False
    if type(uid) is not int or uid<=0 or chat.get("type")!="private" or chat.get("id")!=uid:
        return True
    call("answerCallbackQuery",callback_query_id=q["id"])
    try:
        if not bot_only():
            raise ValueError("Reopen /library")
        match = re.fullmatch(r"(ep|eps):([av]):("+SID+r"):([1-9]\d{0,6})(?::([1-9]\d{0,6}))?",data)
        if not match:
            raise ValueError("Reopen /library")
        mode,fmt,sid,first,last = match.groups()
        if mode=="ep" and last is None:
            deliver(db,uid,sid,fmt,int(first),q["id"],call)
        elif mode=="eps" and last and int(first)<=int(last)<=1000000:
            picker(db,uid,sid,fmt,int(first),int(last),edit_panel(call,q,uid))
        else:
            raise ValueError("Invalid episode")
    except ValueError as exc:
        send(call,uid,str(exc)[:250])
    return True
