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
        CREATE TABLE IF NOT EXISTS native_media_selection(
            user_id INTEGER PRIMARY KEY, story_id TEXT, fmt TEXT, expires INTEGER);
        CREATE TABLE IF NOT EXISTS native_bookmarks(
            user_id INTEGER, story_id TEXT, kind TEXT, episode INTEGER, PRIMARY KEY(user_id,story_id,kind));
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
    if not 1<=first<=last<=1000000:raise ValueError("பகுதி எண்ணைச் சரிபார்க்கவும்.")
    kind=FORMATS[fmt]
    table="visible_"+kind
    latest=db.execute(f"SELECT MAX(number) FROM {table} WHERE story_id=?",(sid,)).fetchone()[0]
    if not latest:raise ValueError("இப்போதைக்கு இந்த வகையில் பகுதிகள் இல்லை.")
    from native_menu import clear
    clear(db,uid)
    expires=int(time.time())+3600
    with db:
        db.execute("INSERT OR REPLACE INTO native_media_selection VALUES(?,?,?,?)",(uid,sid,fmt,expires))
        db.execute("INSERT OR REPLACE INTO chat_story_selection VALUES(?,?,?)",(uid,sid,expires))
    end=min(last,first+9)
    numbers=[r[0] for r in db.execute(f"SELECT number FROM {table} WHERE story_id=? AND number BETWEEN ? AND ? ORDER BY number",(sid,first,end))]
    rows=compact_rows([button(f"▶ Ep {n}",f"ep:{fmt}:{sid}:{n}") for n in numbers])
    nav=[]
    if first>1:
        nav.append(button("‹ முந்தைய 10",f"eps:{fmt}:{sid}:{max(1,first-10)}:{first-1}"))
    if latest>end:
        nav.append(button("அடுத்த 10 ›",f"eps:{fmt}:{sid}:{end+1}:{min(1000000,end+10)}"))
    if nav:rows.append(nav)
    quick=[button(f"கடைசி · {latest}",f"ep:{fmt}:{sid}:{latest}")]
    old=db.execute(f"""SELECT b.episode FROM native_bookmarks b JOIN {table} e
            ON e.story_id=b.story_id AND e.number=b.episode
            WHERE b.user_id=? AND b.story_id=? AND b.kind=?""",(uid,sid,kind)).fetchone()
    if old:quick.append(button(f"தொடர · {old[0]}",f"ep:{fmt}:{sid}:{old[0]}"))
    rows.extend([quick,[button("‹ கதை","story:"+sid),button("முகப்பு","nav:home")]])
    send(call,uid,("🎧 Audio" if fmt=="a" else "🎬 Video")+f" · {first}–{end}\n"+
         ("பகுதியைத் தேர்வு செய்யவும்." if numbers else "இந்த வரம்பில் பகுதிகள் இல்லை.")+
         "\nஎண் அல்லது வரம்பை அனுப்பலாம். உதாரணம் 505 அல்லது 11-20.",rows)


def select_range(db,uid,sid,first,last,call,request_id=None):
    from chat_library import send
    selected=db.execute("SELECT fmt FROM native_media_selection WHERE user_id=? AND story_id=? AND expires>?",
                        (uid,sid,int(time.time()))).fetchone()
    kinds=[selected[0]] if selected else [fmt for fmt,kind in FORMATS.items() if db.execute(
        f"SELECT 1 FROM visible_{kind} WHERE story_id=? AND number BETWEEN ? AND ? LIMIT 1",
        (sid,first,last)).fetchone()]
    if len(kinds)==1:
        try:
            if first==last and type(request_id) is int and request_id>0:
                return deliver(db,uid,sid,kinds[0],first,"typed-"+str(request_id),call)
            return picker(db,uid,sid,kinds[0],first,last,call)
        except ValueError as exc:
            return send(call,uid,str(exc)[:250],[[button("‹ கதை","story:"+sid),button("முகப்பு","nav:home")]])
    if not kinds:return send(call,uid,"இந்த வரம்பில் பகுதிகள் இல்லை.",[[button("‹ கதை","story:"+sid)]])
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
    from channel_sync import check_origin
    check_origin(db,sid,kind,n)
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
    with db:
        db.execute("INSERT OR REPLACE INTO native_bookmarks VALUES(?,?,?,?)",(uid,sid,kind,n))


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
