"""Native Telegram storefront and owner dashboard, independent of Web App."""
import time,re,os
from chat_protection import protect_for,owner_chat
import chat_library as library
import owner_controls as controls
import media_controls as media
import payment_cards
import payment_review as review
import business_controls as business
import release_services as support

CUSTOMER=[["📚 Stories","🔎 Search"],["🎧 My Library","💳 My Plan"],["🧾 My Payments","🎁 Packages"],["🔔 Alerts","💬 Support"],["🏠 Home"]]
OWNER=[["⚙️ Owner Panel","📚 Stories"],["➕ New Series","📂 Manage Series"],["📦 Storage","💰 Payments"],["📊 Reports","💬 Support"],["🏠 Home","🔎 Search"]]
def init_menu(db):
    db.execute("CREATE TABLE IF NOT EXISTS native_menu_state(user_id INTEGER PRIMARY KEY,action TEXT NOT NULL,story_id TEXT NOT NULL,expires INTEGER NOT NULL)")
def clear(db,uid):
    with db:db.execute("DELETE FROM native_menu_state WHERE user_id=?",(uid,))
def remember(db,uid,action,sid=""):
    with db:db.execute("INSERT INTO native_menu_state VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET action=excluded.action,story_id=excluded.story_id,expires=excluded.expires",(uid,action,sid,int(time.time())+600))
def send(call,uid,text,rows=None,keyboard=False):
    kw={"chat_id":uid,"text":text[:4000],"protect_content":protect_for(uid)}
    if keyboard:kw["reply_markup"]={"keyboard":[[{"text":x} for x in row] for row in (OWNER if owner_chat(uid) else CUSTOMER)],"resize_keyboard":True,"is_persistent":True}
    elif rows:kw["reply_markup"]={"inline_keyboard":[[{"text":label,"callback_data":data} for label,data in row] for row in rows]}
    call("sendMessage",**kw)
def btn(label,code):return (label,"nav:"+code)
def home(db,uid,call):
    clear(db,uid)
    count=db.execute("SELECT COUNT(*) FROM stories s WHERE licensed=1 AND (EXISTS(SELECT 1 FROM visible_audio WHERE story_id=s.id) OR EXISTS(SELECT 1 FROM visible_video WHERE story_id=s.id)) AND NOT EXISTS(SELECT 1 FROM story_controls c WHERE c.story_id=s.id AND c.archived=1)").fetchone()[0]
    text="✨ தமிழ் STORY UNIVERSE\n━━━━━━━━━━━━━━━━\nஉங்கள் கதைகள் • உங்கள் உலகம்\n\n📚 Available stories: "+str(count)+"\nகீழே உள்ள menu-வில் தேர்வு செய்யுங்கள்."
    if not count:text+="\nபுதிய கதைகள் தயாராகி வருகின்றன."
    if owner_chat(uid):text+="\n\n👑 Owner access verified"
    send(call,uid,text,keyboard=True)
    if owner_chat(uid):dashboard(db,uid,call)
    else:send(call,uid,"Explore / உங்கள் நூலகம்",[[btn("📚 Browse","stories"),btn("🔎 Search","search")],[btn("🎧 My Library","library"),btn("💳 My Plan","plan")],[btn("🎁 Packages","packages"),btn("💬 Help","support")]])
def dashboard(db,uid,call):
    controls.owner(uid)
    d=support.inbox(db,uid)
    count=db.execute("SELECT COUNT(*),COALESCE(SUM(licensed),0) FROM stories").fetchone()
    audio=db.execute("SELECT COUNT(*) FROM visible_audio").fetchone()[0]
    video=db.execute("SELECT COUNT(*) FROM visible_video").fetchone()[0]
    send(call,uid,f"👑 OWNER CONTROL CENTRE\n━━━━━━━━━━━━━━━━\n📚 Catalogue records: {count[0]}\n✅ Rights enabled: {count[1]}\n🎧 Audio: {audio} | 🎬 Video: {video}\n💰 Pending payments: {d['payments']}\n⚠️ Held imports: {d['imports']}\n💬 Open tickets (first 100): {len(d['tickets'])}\n\nSelect an action:",[[btn("➕ New series","new"),btn("📂 Manage series","series:0")],[btn("📦 Storage","storage"),btn("💰 Payment reviews","payments")],[btn("👥 Staff","staff"),btn("📊 Reports","reports")],[btn("🎁 Global packages","global"),btn("💬 Support inbox","inbox")],[btn("⚙️ Sales settings","sales"),btn("🏠 Home","home")]])
def series(db,uid,call,page=0):
    data=controls.list_series(db,uid,"",page)
    rows=[[btn(("✅ " if s["licensed"] else "📝 ")+s["title"][:54],"s:"+s["id"])] for s in data["items"]]
    nav=[]
    if page>0:nav.append(btn("◀ Previous","series:"+str(page-1)))
    if (page+1)*20<data["total"]:nav.append(btn("Next ▶","series:"+str(page+1)))
    if nav:rows.append(nav)
    rows.append([btn("➕ New series","new"),btn("⬅ Owner","owner")])
    send(call,uid,"📂 Manage Series • "+str(data["total"])+" catalogue records\n📝 Draft/unlicensed · ✅ Rights enabled\nSelect a series.",rows)
def detail(db,uid,call,sid):
    s=controls.detail(db,uid,sid)
    audio=db.execute("SELECT COUNT(*) FROM visible_audio WHERE story_id=?",(sid,)).fetchone()[0]
    video=db.execute("SELECT COUNT(*) FROM visible_video WHERE story_id=?",(sid,)).fetchone()[0]
    route=media.route_detail(db,uid,sid)
    plans="\n".join(p["plan"]+": "+str(p["stars"])+" Stars "+("ON" if p["enabled"] else "OFF") for p in s["plans"]) or "No configured plans"
    text=f"📖 {s['title']}\nID: {sid}\nRights: {'ON' if s['licensed'] else 'OFF'}\nAudio: {audio} · Video: {video}\nSales: {'ON' if s['sales'] else 'OFF'} · Playback: {'ON' if s['playback'] else 'OFF'}\nArchived: {'YES' if s['archived'] else 'NO'}\nStorage: {route['active_channel'] or 'Common / not configured'}\n\n{plans}"
    send(call,uid,text,[[btn("✏️ Rename","e:rename:"+sid),btn("🔗 Info link","e:link:"+sid)],[btn("💵 Set price","e:price:"+sid),btn("📋 Plan ON/OFF","e:plan:"+sid)],[btn("📦 Set storage","e:route:"+sid),btn("🔍 Episodes","e:episodes:"+sid)],[btn("📄 Rights record","e:rights:"+sid),btn("Rights ON/OFF","e:license:"+sid)],[btn("Sales ON/OFF","e:sales:"+sid),btn("Playback ON/OFF","e:playback:"+sid)],[btn("Archive / Restore","e:archived:"+sid),btn("⬅ Series","series:0")]])
PROMPTS={
"new":"Enter series details in ONE message:\nTitle | original / human / ai | ownership or distribution rights reference\nExample: சிவரூபம் | original | Own original script\nCreates an unlicensed draft. /cancel to exit.",
"rename":"Enter new series title.",
"link":"Enter public https://t.me/username link, or clear.",
"price":"Enter plan | reference INR | Stars\nExample: monthly | 30 | 50\nAllowed: weekly, monthly, lifetime.",
"plan":"Enter plan | on/off\nExample: weekly | off",
"route":"Enter private channel ID | rights reference\nExample: -1001234567890 | Own archive\nBot must already be channel admin. Use common | reference for common vault.",
"episodes":"Enter audio or video | start | end (max 100)\nExample: audio | 1 | 20",
"rights":"Enter genuine ownership/distribution rights reference. This does not enable licensing.",
"license":"Type CONFIRM RIGHTS to enable licensing, or off to suspend. You must have distribution rights.",
"sales":"Type on or off for new series sales.",
"playback":"Type on or off for series playback.",
"archived":"Type on to archive or off to restore.",
"search":"Type a story title in Tamil or English.",
"ticket":"Enter topic | issue (payment, access, audio, video, other). Do not send passwords or OTPs.",
"reply":"Enter ticket ID | reply.",
"salesglobal":"Type on or off. Server safety and HTTPS gates still apply.",
"staffedit":"Enter numeric user ID | review on/off | pricing on/off | reports on/off",
"globaledit":"Enter all/combo | key | weekly/monthly/lifetime | Stars | comma-separated series IDs (blank for all) | on/off"
}
def prompt(db,uid,call,action,sid=""):
    remember(db,uid,action,sid)
    send(call,uid,PROMPTS[action]+"\n/cancel to return.",[[btn("❌ Cancel","home")]])
def action(db,uid,call,code):
    if code=="home":home(db,uid,call);return
    clear(db,uid)
    if code=="stories":library.catalogue(db,uid,uid,call);return
    if code=="search":prompt(db,uid,call,"search");return
    if code=="library":
        rows=db.execute("SELECT id,title FROM stories WHERE licensed=1 ORDER BY title").fetchall()
        from store import allowed
        found=[r for r in rows if allowed(db,uid,r["id"])]
        send(call,uid,"🎧 My Library\n"+("Choose your story." if found else "No active story access yet."),[[("📖 "+r["title"][:55],"story:"+r["id"])] for r in found[:30]]+[[btn("🏠 Home","home")]])
        return
    if code=="plan":payment_cards.plan(db,uid,call);return
    if code=="orders":payment_cards.orders(db,uid,call);return
    if code=="packages":
        from miniapp_mode import miniapp_url
        from owner_controls import payments_open
        active=bool(miniapp_url()) and payments_open(db,os.getenv("LIVE_PAYMENTS_ENABLED","false").lower()=="true")
        offers=support.public_offers(db,uid)
        body="\n".join(r["title"]+" • "+r["plan"]+" • "+str(r["stars"])+" Stars" for r in offers) or "No configured packages yet."
        send(call,uid,"🎁 Packages\n"+body+("\nUse /all or /combo to purchase." if active else "\nNew purchases are currently disabled."),[[btn("📚 Stories","stories"),btn("🏠 Home","home")]]);return
    if code=="alerts":
        send(call,uid,"🔔 Renewal reminders\nNo automatic payment.",[[btn("ON","alert:on"),btn("OFF","alert:off")]]);return
    if code in ("alert:on","alert:off"):
        with db:db.execute("INSERT INTO renewal_preferences VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET enabled=excluded.enabled",(uid,int(code.endswith(":on"))))
        send(call,uid,"Reminder preference saved. Delivery depends on server configuration.");return
    if code=="support":
        send(call,uid,"💬 Customer Support\nChoose an action.",[[btn("➕ New ticket","ticket"),btn("My tickets","tickets")],[btn("🏠 Home","home")]]);return
    if code=="ticket":prompt(db,uid,call,"ticket");return
    if code=="tickets":
        rows=support.my_tickets(db,uid)
        send(call,uid,"\n\n".join(r["topic"]+" • "+r["state"]+"\n"+r["message"]+"\n"+(r["reply"] or "Awaiting reply") for r in rows[:10]) or "No support tickets.");return
    controls.owner(uid)
    if code=="owner":dashboard(db,uid,call)
    elif code=="new":prompt(db,uid,call,"new")
    elif re.fullmatch(r"series:\d{1,4}",code):series(db,uid,call,int(code.split(":")[1]))
    elif re.fullmatch(r"s:[A-Za-z0-9_-]{1,40}",code):detail(db,uid,call,code[2:])
    elif code.startswith("e:"):
        _,a,sid=code.split(":",2)
        if a not in ("rename","link","price","plan","route","episodes","rights","license","sales","playback","archived"):raise ValueError("Unknown action")
        controls.detail(db,uid,sid);prompt(db,uid,call,a,sid)
    elif code=="storage":
        q=media.review_queue(db,uid)
        send(call,uid,"📦 Storage & Imports\nHeld items: "+str(len(q))+"\n"+("\n".join(str(x["chat"])+"/"+str(x["message"])+" • "+str(x["reason"]) for x in q[:10]) or "No held imports.")+"\nSelect a series to configure its archive.",[[btn("📂 Select series","series:0"),btn("⬅ Owner","owner")]])
    elif code=="payments":
        rows=review.pending(db,uid)
        send(call,uid,"💰 Pending payment reviews\n"+("\n".join(x["order_id"]+" • "+str(x["stars"])+" Stars" for x in rows)[:3300] or "No pending receipts.")+"\nUse /approve ORDER after independent review.",[[btn("⬅ Owner","owner")]])
    elif code=="reports":dashboard(db,uid,call)
    elif code=="staff":
        staff=business.staff_map(db)
        send(call,uid,"👥 Staff permissions\n"+("\n".join(str(k)+" • "+", ".join(p for p,v in perms.items() if v) for k,perms in staff.items()) or "No independent staff."),[[btn("Edit staff permissions","staffedit"),btn("⬅ Owner","owner")]])
    elif code=="global":
        send(call,uid,"🎁 Global offers\n"+("\n".join(k+" • "+v["plan"]+" • "+str(v["stars"])+" Stars • "+("ON" if v["enabled"] else "OFF") for kind in ("all","combo") for k,v in business.offers(db,kind).items()) or "No configured offers."),[[btn("Edit offer","globaledit"),btn("⬅ Owner","owner")]])
    elif code=="inbox":
        tickets=support.inbox(db,uid)["tickets"]
        send(call,uid,"💬 Support inbox\n"+("\n\n".join(x["id"]+" • "+x["topic"]+"\n"+x["message"] for x in tickets[:8]) or "No open tickets"),[[btn("Reply to ticket","reply"),btn("⬅ Owner","owner")]])
    elif code=="sales":
        send(call,uid,"⚙️ Sales settings\nNew payments require server enablement and HTTPS.",[[btn("Change sales switch","salesglobal"),btn("⬅ Owner","owner")]])
    elif code in ("reply","salesglobal","staffedit","globaledit"):prompt(db,uid,call,code)
    else:raise ValueError("Unknown menu action")
def onoff(s):
    if s not in ("on","off"):raise ValueError("Type on or off")
    return s=="on"
def input_value(db,uid,call,state,text):
    a,sid=state["action"],state["story_id"]
    if a=="search":clear(db,uid);library.catalogue(db,uid,uid,call,search=text[:150]);return
    parts=[x.strip() for x in text.split("|")]
    if a=="ticket":
        if len(parts)!=2:raise ValueError("Use topic | issue")
        ident=support.ticket(db,uid,*parts);clear(db,uid);send(call,uid,"Ticket created: "+ident);return
    controls.owner(uid)
    if a=="new" and len(parts)==3:
        sid=media.create_series(db,uid,*parts)
    elif a=="rename":controls.update(db,uid,sid,"title",text)
    elif a=="link":controls.update(db,uid,sid,"public_link","" if text=="clear" else text)
    elif a=="price" and len(parts)==3:review.set_package(db,uid,sid,parts[0],int(parts[1]),int(parts[2]))
    elif a=="plan" and len(parts)==2:controls.set_plan(db,uid,sid,parts[0],onoff(parts[1]))
    elif a=="route" and len(parts)==2:media.set_route(db,uid,sid,"" if parts[0]=="common" else parts[0],parts[1],call)
    elif a=="episodes" and len(parts)==3:
        data=media.inventory(db,uid,sid,parts[0],int(parts[1]),int(parts[2]))
        clear(db,uid);send(call,uid,"\n".join("Ep "+str(x["number"])+" • "+x["state"] for x in data),[[btn("⬅ Series","s:"+sid)]]);return
    elif a=="rights":
        if not 1<=len(text.strip())<=240:raise ValueError("Rights reference must be 1–240 characters")
        with db:
            db.execute("BEGIN IMMEDIATE");controls.ensure(db,sid)
            db.execute("INSERT INTO series_rights VALUES(?,?) ON CONFLICT(story_id) DO UPDATE SET reference=excluded.reference",(sid,text.strip()))
            controls.audit(db,uid,"rights_reference",sid,{"recorded":True})
    elif a=="license":
        if text not in ("CONFIRM RIGHTS","off"):raise ValueError("Use CONFIRM RIGHTS or off")
        media.license_series(db,uid,sid,text=="CONFIRM RIGHTS")
    elif a in ("sales","playback","archived"):controls.update(db,uid,sid,a,onoff(text))
    elif a=="reply" and len(parts)==2:support.answer(db,uid,*parts)
    elif a=="salesglobal":controls.set_payments(db,uid,onoff(text))
    elif a=="staffedit" and len(parts)==4:business.set_staff(db,uid,int(parts[0]),dict(zip(("review","pricing","reports"),map(onoff,parts[1:]))))
    elif a=="globaledit" and len(parts)==6:business.set_offer(db,uid,parts[0],parts[1],parts[2],int(parts[3]),[x.strip() for x in parts[4].split(",") if x.strip()],onoff(parts[5]))
    else:raise ValueError("Invalid input. Follow the format above.")
    clear(db,uid);send(call,uid,"✅ Saved successfully.")
    if sid:detail(db,uid,call,sid)
    else:dashboard(db,uid,call)
KEYS={"🏠 Home":"home","📚 Stories":"stories","🔎 Search":"search","🎧 My Library":"library","💳 My Plan":"plan","🧾 My Payments":"orders","🎁 Packages":"packages","🔔 Alerts":"alerts","💬 Support":"support","⚙️ Owner Panel":"owner","➕ New Series":"new","📂 Manage Series":"series:0","📦 Storage":"storage","💰 Payments":"payments","📊 Reports":"reports","/menu":"home","/owner":"owner","/support":"support","/manage":"series:0","/home":"home","/cancel":"home"}
def message(db,uid,chat,text,call):
    if uid!=chat:return False
    text=text.strip()
    code="home" if text=="/start" or text.startswith("/start ") else KEYS.get(text)
    try:
        if code:action(db,uid,call,code);return True
        if text.startswith("/"):clear(db,uid);return False
        state=db.execute("SELECT * FROM native_menu_state WHERE user_id=? AND expires>?",(uid,int(time.time()))).fetchone()
        if state:input_value(db,uid,call,state,text);return True
    except (ValueError,TypeError,OverflowError) as e:send(call,uid,str(e)[:350]);return True
    return False
def callback(db,q,call):
    code=q.get("data","")
    if not isinstance(code,str) or not code.startswith("nav:"):return False
    uid=q.get("from",{}).get("id");chat=q.get("message",{}).get("chat",{})
    if chat.get("type")!="private" or chat.get("id")!=uid:
        call("answerCallbackQuery",callback_query_id=q["id"],text="Private chat only");return True
    call("answerCallbackQuery",callback_query_id=q["id"])
    try:action(db,uid,call,code[4:])
    except (ValueError,TypeError,OverflowError) as e:send(call,uid,str(e)[:350])
    return True
def register_commands(call):
    commands=[{"command":a,"description":b} for a,b in [("start","Main menu"),("menu","Show buttons"),("library","Browse stories"),("myplan","Subscription status"),("myorders","Payment history"),("support","Customer support"),("whoami","My Telegram ID and role"),("cancel","Cancel current action")]]
    call("setMyCommands",commands=commands,scope={"type":"all_private_chats"})
    from business_controls import bootstrap
    owner,_=bootstrap()
    if owner:call("setMyCommands",commands=commands+[{"command":"owner","description":"Owner dashboard"},{"command":"manage","description":"Manage series"},{"command":"payments","description":"Payment reviews"}],scope={"type":"chat","chat_id":owner})
