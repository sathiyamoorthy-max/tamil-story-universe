"""Tamil chat catalogue and episode selection; optional web player or protected native delivery."""
import re,time,json,os,urllib.error
from urllib.parse import urlsplit,urlunsplit,parse_qsl,urlencode
from store import allowed
from owner_controls import row as control_row,sale_open
from miniapp_mode import miniapp_url,bot_only
import native_delivery
from chat_protection import protect_for
from navigation_ui import compact_rows,edit_panel
PAGE=6
def init_chat(db):
    from native_menu import init_menu
    init_menu(db)
    native_delivery.init(db)
    db.execute("CREATE TABLE IF NOT EXISTS chat_story_selection(user_id INTEGER PRIMARY KEY,story_id TEXT,expires INTEGER)")
def range_value(text):
    m=re.fullmatch(r"([0-9]{1,7})(?:\s*[-–]\s*([0-9]{1,7}))?",text.strip())
    if not m: raise ValueError("Invalid range")
    a,b=int(m[1]),int(m[2] or m[1])
    if not 1<=a<=b<=1000000 or b-a>=100: raise ValueError("Choose 1–100 episodes")
    return a,b
def player_url(url,sid,a,b):
    u=urlsplit(url)
    if u.scheme!="https" or not u.hostname or u.username or u.password: raise ValueError("HTTPS player required")
    query=[(k,v) for k,v in parse_qsl(u.query) if k not in ("story","start","end")]
    return urlunsplit((u.scheme,u.netloc,u.path,urlencode(query+[("story",sid),("start",a),("end",b)]),""))
def send(call,chat,text,buttons=None):
    kw={"chat_id":chat,"text":text,"protect_content":protect_for(chat)}
    if buttons: kw["reply_markup"]={"inline_keyboard":buttons}
    return call("sendMessage",**kw)
def catalogue(db,uid,chat,call,page=0,search=None):
    from native_menu import clear
    clear(db,uid)
    rows=db.execute("SELECT id,title,genre FROM stories WHERE licensed=1 AND (EXISTS(SELECT 1 FROM visible_audio e WHERE e.story_id=stories.id) OR EXISTS(SELECT 1 FROM visible_video v WHERE v.story_id=stories.id)) ORDER BY title,id").fetchall()
    from owner_controls import playback_open
    rows=[r for r in rows if playback_open(db,uid,r["id"]) and (not control_row(db,r["id"])["archived"] or allowed(db,uid,r["id"]))]
    if search:
        from customer_experience import matches
        rows=[r for r in rows if matches(search,r["title"],r["genre"],*[a[0] for a in db.execute("SELECT alias FROM story_title_aliases WHERE story_id=?",(r["id"],))])]
    page=max(0,min(page,max(0,(len(rows)-1)//PAGE)))
    buttons=compact_rows([{"text":("🔓 " if allowed(db,uid,r["id"]) else "🔒 ")+r["title"][:36],"callback_data":"story:"+r["id"]} for r in rows[page*PAGE:(page+1)*PAGE]])
    prefix="libq:" if search else "lib:"
    if search:
        with db:db.execute("INSERT INTO native_menu_filter VALUES(?,'customer',?) ON CONFLICT(user_id,scope) DO UPDATE SET query=excluded.query",(uid,search))
    nav=[]
    if page:nav.append({"text":"◀ Prev","callback_data":prefix+str(page-1)})
    nav.append({"text":f"{page+1}/{max(1,(len(rows)+PAGE-1)//PAGE)}","callback_data":"nav:noop"})
    if (page+1)*PAGE<len(rows):nav.append({"text":"Next ▶","callback_data":prefix+str(page+1)})
    buttons.append(nav)
    buttons.append([{"text":"🔎 Search","callback_data":"nav:search"},{"text":"🏠 Home","callback_data":"nav:home"}])
    if miniapp_url():buttons.append([{"text":"My Library / Player","web_app":{"url":miniapp_url()}}])
    send(call,chat,"📚 தமிழ் Story Universe\nகதையைத் தேர்வு செய்யுங்கள் அல்லது பெயரை அனுப்புங்கள்.\nகிடைக்கும் கதைகள்: "+str(len(rows)),buttons)
def card(db,uid,chat,sid,call):
    from native_menu import clear
    clear(db,uid)
    row=db.execute("SELECT title,genre FROM stories WHERE id=? AND licensed=1",(sid,)).fetchone()
    from owner_controls import playback_open
    if not row or not playback_open(db,uid,sid) or (control_row(db,sid)["archived"] and not allowed(db,uid,sid)): send(call,chat,"கதை கிடைக்கவில்லை.");return
    stats=db.execute("SELECT COUNT(*),MIN(number),MAX(number) FROM visible_audio WHERE story_id=?",(sid,)).fetchone()
    vstats=db.execute("SELECT COUNT(*),MIN(number),MAX(number) FROM visible_video WHERE story_id=?",(sid,)).fetchone()
    unlocked=allowed(db,uid,sid)
    prev=db.execute("SELECT episode FROM progress WHERE user_id=? AND story_id=? ORDER BY updated DESC LIMIT 1",(uid,sid)).fetchone() if unlocked else None
    text="📖 "+row["title"]+"\n\nமொழி: தமிழ்\n🎧 Audio episodes: "+str(stats[0])
    from customer_experience import profile
    meta=profile(db,sid)
    if stats[0]: text+=" (Ep "+str(stats[1])+" – "+str(stats[2])+")"
    text+="\n🎬 Video episodes: "+str(vstats[0])
    if vstats[0]:text+=" (Ep "+str(vstats[1])+" – "+str(vstats[2])+")"
    text+="\n"+("🔓 Access active" if unlocked else "🔒 Access required")
    if row["genre"]:text+="\nவகை · "+row["genre"][:80]
    if meta["status"]!="unknown":text+="\n"+meta["status"]
    if meta.get("description"):text+="\n"+meta["description"][:280]
    buttons=[]
    if bot_only():
        from rewards import eligible_trials
        if not unlocked and sid in eligible_trials(db,uid):buttons.append([{"text":"Free trial","callback_data":"nav:trial:"+sid}])
        buttons.extend(native_delivery.options(db,uid,sid,unlocked,stats[0],vstats[0]))
        if unlocked:
            text+="\nAudio / Video தேர்வு செய்யவும் அல்லது 1-10, 505 போல எண் அனுப்பவும்."
        text+="\nபுதிதாகப் பெறும்போது சந்தா சரிபார்க்கப்படும். ஏற்கெனவே பெற்ற கோப்புகளைத் திரும்பப் பெற இயலாது."
    if unlocked and (miniapp_url() or bot_only()):
        if not bot_only():text+="\nகடைசியாக கேட்டது: "+("Ep "+str(prev[0]) if prev else "இன்னும் தொடங்கவில்லை")+"\n\nஎபிசோடு எண்ணை அனுப்பவும்: 1-10 அல்லது 505 (அதிகபட்சம் 100)."
        with db: db.execute("INSERT INTO chat_story_selection VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET story_id=excluded.story_id,expires=excluded.expires",(uid,sid,int(time.time())+3600))
    else:
        with db: db.execute("DELETE FROM chat_story_selection WHERE user_id=?",(uid,))
        if not unlocked and miniapp_url():text+="\nஉங்களுக்கு ஏற்ற package-ஐ தேர்வு செய்யுங்கள்."
    if not bot_only() and (not unlocked or not db.execute("SELECT 1 FROM grants WHERE user_id=? AND story_id=? AND revoked=0 AND expires IS NULL",(uid,sid)).fetchone()):
        from payment_review import packages
        from business_controls import duration
        labels={"weekly":"7 நாட்கள்","monthly":str(duration(db,"monthly"))+" நாட்கள்","yearly":"365 நாட்கள்","lifetime":"Lifetime"}
        for offer in sorted(packages(db,sid),key=lambda x:("weekly","monthly","yearly","lifetime").index(x["plan"])):
            payload="offer:"+sid+":"+offer["plan"]+":"+str(offer["stars"])
            if len(payload.encode())<=64:buttons.append([{"text":labels[offer["plan"]]+" — "+str(offer["stars"])+" ⭐","callback_data":payload}])
        if not unlocked and not buttons and sale_open(db,sid) and not control_row(db,sid)["managed_packages"]:text+="\nவாங்குவதற்கு /buy "+sid
        elif not unlocked and not buttons:text+="\nபுதிய விற்பனை தற்போது கிடைக்கவில்லை."
    if unlocked and vstats[0] and miniapp_url():buttons.append([{"text":"🎬 Video Player","web_app":{"url":player_url(miniapp_url(),sid,vstats[1],min(vstats[2],vstats[1]+99))+"&mode=video"}}])
    from payment_review import configured
    from owner_controls import payments_open
    if not (miniapp_url() and payments_open(db,os.getenv("LIVE_PAYMENTS_ENABLED","false").lower()=="true") and configured(db)):
        buttons=[b for b in buttons if not any(x.get("callback_data","").startswith("offer:") for x in b)]
        text+="\nNew purchases are not enabled yet."
    if not bot_only() and not miniapp_url():text+="\nProtected player is not enabled yet."
    public_link=control_row(db,sid)["public_link"]
    if public_link and not bot_only():buttons.append([{"text":"Series information","url":public_link}])
    buttons.append([{"text":"📚 Story list","callback_data":"lib:0"},{"text":"🏠 Home","callback_data":"nav:home"}])
    # Optional operator-supplied Telegram photo ID, no external cover harvesting.
    covers=json.loads(os.getenv("STORY_COVER_FILE_IDS_JSON","{}"))
    cover=covers.get(sid) if isinstance(covers,dict) else None
    if not cover:
        channel=db.execute("SELECT photo FROM channel_links WHERE sid=? AND state='ready' AND photo IS NOT NULL ORDER BY checked DESC LIMIT 1",(sid,)).fetchone()
        if channel:cover=channel[0]
    if isinstance(cover,str) and re.fullmatch(r"[A-Za-z0-9_-]{10,512}",cover):
        try:
            call("sendPhoto",chat_id=chat,photo=cover,caption=text[:1024],protect_content=protect_for(chat),reply_markup={"inline_keyboard":buttons})
            return
        except urllib.error.HTTPError as exc:
            if exc.code!=400:raise
    send(call,chat,text,buttons)
def callback(db,q,call):
    m=q.get("message",{});uid=q.get("from",{}).get("id");chat=m.get("chat",{})
    if chat.get("type")!="private" or chat.get("id")!=uid: return False
    data=q.get("data","")
    if not isinstance(data,str) or not (data.startswith("story:") or data.startswith("lib:") or data.startswith("libq:")):return False
    call("answerCallbackQuery",callback_query_id=q["id"])
    panel=edit_panel(call,q,uid)
    if data.startswith("story:"):card(db,uid,uid,data[6:],panel)
    elif re.fullmatch(r"libq?:\d{1,6}",data):
        r=db.execute("SELECT query FROM native_menu_filter WHERE user_id=? AND scope='customer'",(uid,)).fetchone() if data.startswith("libq:") else None
        catalogue(db,uid,uid,panel,int(data.split(":")[1]),r[0] if r else None)
    return True
def message(db,uid,chat,text,call,request_id=None):
    text=text.strip()
    if text=="/library" or text=="/start" or text.startswith("/start ref_"):
        catalogue(db,uid,chat,call);return True
    if not text or text.startswith("/"):return False
    if re.fullmatch(r"[0-9\s–-]+",text):
        row=db.execute("SELECT story_id FROM chat_story_selection WHERE user_id=? AND expires>?",(uid,int(time.time()))).fetchone()
        if not row: send(call,chat,"முதலில் /library மூலம் கதையைத் தேர்வு செய்யுங்கள்.");return True
        sid=row[0]
        if not allowed(db,uid,sid):send(call,chat,"Access expired. Renew your story pass.");return True
        try:a,b=range_value(text)
        except ValueError:send(call,chat,"1-10 அல்லது 505 போல அனுப்புங்கள். அதிகபட்சம் 100.");return True
        if bot_only():
            if chat!=uid:return True
            native_delivery.select_range(db,uid,sid,a,b,call,request_id)
            return True
        count=db.execute("SELECT COUNT(*) FROM visible_audio WHERE story_id=? AND number BETWEEN ? AND ?",(sid,a,b)).fetchone()[0]
        if not count:send(call,chat,"இந்த range-ல் எபிசோடுகள் கிடைக்கவில்லை.");return True
        if not miniapp_url():
            send(call,chat,f"Ep {a}–{b}: {count} available. Protected playback is not enabled yet.");return True
        send(call,chat,f"🎧 Ep {a}–{b}: {count} கிடைக்கும் எபிசோடுகள். கீழே Play அழுத்துங்கள்.",[[{"text":"▶ பாதுகாப்பான Player","web_app":{"url":player_url(os.environ["MINIAPP_URL"],sid,a,b)}}]])
        return True
    if len(text)<=150:catalogue(db,uid,chat,call,search=text);return True
    return False
