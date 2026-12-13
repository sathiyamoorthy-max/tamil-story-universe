"""Native Telegram storefront and owner dashboard, independent of Web App."""
import json,time,re,os,sqlite3,urllib.error,secrets
from navigation_ui import compact_rows,edit_panel
from chat_protection import protect_for,owner_chat
import chat_library as library
import owner_controls as controls
import media_controls as media
import payment_cards
import payment_review as review
import business_controls as business
import release_services as support
import native_office
import telegram_panels
import provider_hub
import channel_ui
from miniapp_mode import bot_only

CUSTOMER=[["📚 கதைகள்","🔎 தேடல்"],["🎧 என் நூலகம்","💳 சந்தா"],["🏠 முகப்பு","👤 கணக்கு"]]
OWNER=[["⚙️ Owner Panel","📚 Stories"],["📂 Manage Series","🔎 Search"],["🏠 Home","💬 Support"]]
def init_menu(db):
    provider_hub.init(db)
    db.execute("CREATE TABLE IF NOT EXISTS native_gift_form(actor INTEGER PRIMARY KEY,nonce TEXT,sid TEXT,recipient INTEGER,expires INTEGER)")
    db.execute("CREATE TABLE IF NOT EXISTS native_menu_choice(user_id INTEGER PRIMARY KEY,nonce TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS native_menu_filter(user_id INTEGER,scope TEXT,query TEXT NOT NULL,PRIMARY KEY(user_id,scope))")
    db.execute("CREATE TABLE IF NOT EXISTS native_menu_state(user_id INTEGER PRIMARY KEY,action TEXT NOT NULL,story_id TEXT NOT NULL,expires INTEGER NOT NULL)")
def clear(db,uid):
    with db:
        db.execute("DELETE FROM chat_story_selection WHERE user_id=?",(uid,))
        db.execute("DELETE FROM native_media_selection WHERE user_id=?",(uid,))
        db.execute("DELETE FROM native_menu_state WHERE user_id=?",(uid,))
        db.execute("DELETE FROM native_menu_choice WHERE user_id=?",(uid,))
        db.execute("DELETE FROM native_gift_form WHERE actor=?",(uid,))
def remember(db,uid,action,sid=""):
    with db:db.execute("INSERT INTO native_menu_state VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET action=excluded.action,story_id=excluded.story_id,expires=excluded.expires",(uid,action,sid,int(time.time())+600))
def send(call,uid,text,rows=None,keyboard=False):
    kw={"chat_id":uid,"text":text[:4000],"protect_content":protect_for(uid)}
    if keyboard:kw["reply_markup"]={"keyboard":[[{"text":x} for x in row] for row in (OWNER if owner_chat(uid) else CUSTOMER)],"resize_keyboard":True,"is_persistent":False,"one_time_keyboard":True,"input_field_placeholder":"ஒரு விருப்பத்தைத் தேர்ந்தெடுக்கவும்"}
    elif rows:kw["reply_markup"]={"inline_keyboard":[[{"text":label,"callback_data":data} for label,data in row] for row in rows]}
    call("sendMessage",**kw)
def btn(label,code):return (label,"nav:"+code)
def home(db,uid,call,keyboard=True):
    clear(db,uid)
    if owner_chat(uid):
        if keyboard:send(call,uid,"Owner access verified · தமிழ் Story Universe",keyboard=True)
        return dashboard(db,uid,call)
    if keyboard:send(call,uid,"தமிழ் Story Universe · கதைகளைத் தேர்ந்தெடுக்கவும்",keyboard=True)
    rows=[[btn("📚 அனைத்துக் கதைகள்","stories"),btn("🔎 தேடல்","search")],
          [btn("🎧 Audio","filter:audio:0"),btn("🎬 Video","filter:video:0")],
          [btn("முன்கூட்டிய பகுதிகள்","filter:advance:0"),btn("வகைகள்","browse")],
          [btn("என் நூலகம்","library"),btn("என் சந்தா","plan")],
          [btn("திட்டங்கள்","packages"),btn("என் கணக்கு","account")],
          [btn("புதியவை","filter:latest:0"),btn("உதவி","help")]]
    if review.role(uid,db)=="admin":rows.append([btn("Staff reviews","payments")])
    send(call,uid,"முகப்பு · உங்கள் கதைகள்",rows)

def dashboard(db,uid,call):
    controls.owner(uid)
    d=support.inbox(db,uid)
    count=db.execute("SELECT COUNT(*),COALESCE(SUM(licensed),0) FROM stories").fetchone()
    send(call,uid,f"OWNER CONTROL CENTRE\nகதைகள் {count[0]} · உரிமம் {count[1]}\nஆய்வு {d['imports']} · உதவி {len(d['tickets'])}",
         [[btn("＋ Connect Channel","connect"),btn("Bulk Connect","bulkconnect")],
          [btn("Connected Channels","channels:0"),btn("Sync Now","syncchannels")],
          [btn("Task History","jobs"),btn("கதைகள்","series:0")],
          [btn("Integration Centre","integrations"),btn("Dealers","dealers")],
          [btn("வாடிக்கையாளர்","customers:0"),btn("சந்தா / பரிசு","passes")],
          [btn("வணிகம்","business"),btn("அமைப்புகள்","settings")]])

def series(db,uid,call,page=0,filtered=False):
    controls.owner(uid)
    query=""
    if filtered:
        r=db.execute("SELECT query FROM native_menu_filter WHERE user_id=? AND scope='owner'",(uid,)).fetchone()
        query=r[0] if r else ""
    data=controls.list_series(db,uid,query,page,page_size=6)
    pages=max(1,(data["total"]+5)//6)
    if page>=pages:page=pages-1;data=controls.list_series(db,uid,query,page,page_size=6)
    prefix="seriesq:" if filtered else "series:"
    rows=compact_rows([btn(("✅ " if s["licensed"] else "📝 ")+s["title"][:36],"s:"+s["id"]) for s in data["items"]])
    nav=[]
    if page>0:nav.append(btn("◀ Prev",prefix+str(page-1)))
    nav.append(btn(f"{page+1}/{pages}","noop"))
    if page+1<pages:nav.append(btn("Next ▶",prefix+str(page+1)))
    rows.insert(0,[btn("🔎 Find series","osearch"),btn("All series","series:0")])
    rows.append(nav)
    rows.append([btn("➕ New","new"),btn("⬅ Owner","owner")])
    send(call,uid,f"📂 Manage Series\nPage {page+1}/{pages} • {data['total']} records\n📝 Draft · ✅ Rights recorded"+("\nSearch: "+query if filtered else "")+("\nNo matches." if not data["items"] else ""),rows)
def detail(db,uid,call,sid):
    s=controls.detail(db,uid,sid)
    audio=db.execute("SELECT COUNT(*) FROM visible_audio WHERE story_id=?",(sid,)).fetchone()[0]
    video=db.execute("SELECT COUNT(*) FROM visible_video WHERE story_id=?",(sid,)).fetchone()[0]
    route=media.route_detail(db,uid,sid)
    from intake_ops import enabled
    intake="ON" if enabled(db,sid) else "PAUSED"
    plans="\n".join(p["plan"]+": "+str(p["stars"])+" Stars "+("ON" if p["enabled"] else "OFF") for p in s["plans"]) or "No configured plans"
    text=f"📖 {s['title']}\nID: {sid}\nRights: {'ON' if s['licensed'] else 'OFF'}\nVault · Audio: {audio} · Video: {video}\nSales: {'ON' if s['sales'] else 'OFF'} · Playback: {'ON' if s['playback'] else 'OFF'}\nArchived: {'YES' if s['archived'] else 'NO'}\nTelegram intake: {intake}\nStorage: {route['active_channel'] or 'Common / not configured'}\n\n{plans}"
    def edit(label,key):return btn(label,"e:"+key+":"+sid)
    import channel_sync
    connected=db.execute("SELECT * FROM channel_links WHERE sid=? ORDER BY title LIMIT 6",(sid,)).fetchall()
    if connected:
        text+="\n\nமேலே உள்ளவை சேமித்த பகுதிகள். மூலச் சேனல்களின் நிலை"
        for link in connected:
            data=channel_sync.inventory(db,uid,link["chat"],"audio")
            text+="\n"+link["title"][:35]+" · "+(f"Audio {data['indexed']} · கடைசி {data['latest'] or '—'}" if link["finished"] else "வரலாறு முழுமையில்லை")
    else:text+="\nபழைய பதிவுகளைத் தேட சேனலை இணைக்கவும்."
    rows=[[btn("🎁 இலவச அனுமதி","giftto:"+sid)],
          [btn("சேனலை இணைக்க","connect"),btn("சேனல்கள்","channels:0")],
          [edit("Source mapping","source"),edit("Storage","route")],
          [edit("Customer access","block"),edit("Visibility","visibility")],
          [edit("Free preview","preview"),edit("Intake","intake")],
          [btn("Missing episodes","gaps:"+sid),edit("Inventory","episodes")],
          [btn("Edit & pricing","manage:"+sid),btn("Series","series:0")]]
    if s["licensed"] and not s["archived"] and (route["active_channel"] or db.execute(
            "SELECT 1 FROM managed_vault_routes WHERE story_id=?",(sid,)).fetchone()):
        rows.insert(0,[btn("Import files","upload:"+sid)])
    send(call,uid,text,rows)
PROMPTS={
"new":"Enter series details in ONE message:\nTitle | original / human / ai | ownership or distribution rights reference\nExample: சிவரூபம் | original | Own original script\nCreates an unlicensed draft. /cancel to exit.",
"rename":"Enter new series title.",
"link":"Enter public https://t.me/username link, or clear.",
"price":"Enter plan | reference INR | Stars\nExample: monthly | 30 | 50\nAllowed: weekly, monthly, yearly, lifetime.",
"plan":"Enter plan | on/off\nExample: weekly | off",
"route":"Enter private channel ID | rights reference\nExample: -1001234567890 | Own archive\nBot must already be channel admin. Use common | reference for common vault.",
"intake":"Type on to resume Telegram intake or off to pause (queued media is retained).",
"intakeretry":"Enter chat ID | message ID from a verified pre-copy network or mapping failure (correct source/rights first). Unknown copy outcomes cannot be retried here.",
"intakecancel":"Enter chat ID | message ID for an import that has not begun copying.",
"intakeglobal":"Type on to resume Telegram intake across the library or off to pause. Per-series settings still apply.",
"episodes":"Enter audio or video | start | end (max 100)\nExample: audio | 1 | 20",
"source":"Enter authorized channel ID | exact caption alias | rights reference | on/off. Only sources you have permission to distribute.",
"block":"Enter customer ID | on/off | reason (on blocks access). Existing purchases retained.",
"visibility":"Enter audio/video | episode number | hide/restore | reason.",
"preview":"Enter audio/video | episode number | on/off. Only a licensed visible episode may be selected.",
"rights":"Enter genuine ownership/distribution rights reference. This does not enable licensing.",
"license":"Type CONFIRM RIGHTS to enable licensing, or off to suspend. You must have distribution rights.",
"sales":"Type on or off for new series sales.",
"playback":"Type on or off for series playback.",
"archived":"Type on to archive or off to restore.",
"search":"கதையின் பெயரைத் தமிழிலோ ஆங்கிலத்திலோ உள்ளிடுங்கள். / Type a story title in Tamil or English.",
"osearch":"Type a series name to search all owner records, including drafts.",
"ticket":"உங்கள் சிக்கலை ஒரு செய்தியாக அனுப்புங்கள். OTP, கடவுச்சொல் வேண்டாம்.",
"reply":"Enter ticket ID | reply.",
"salesglobal":"Type on or off. Server payment gates still apply.",
"staffedit":"Enter numeric user ID | review on/off | pricing on/off | reports on/off",
"globaledit":"Enter all/combo | key | weekly/monthly/yearly/lifetime | Stars | comma-separated series IDs (blank for all) | on/off"
}
PROMPTS.update(telegram_panels.PROMPTS)
PROMPTS.update(provider_hub.PROMPTS)
PROMPTS.update({"office:"+k:v for k,v in native_office.PROMPTS.items()})
def prompt(db,uid,call,action,sid=""):
    if action not in ("search","ticket","promo","request"):controls.owner(uid)
    remember(db,uid,action,sid)
    rows=[]
    nonce=secrets.token_hex(8)
    with db:db.execute("INSERT INTO native_menu_choice VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET nonce=excluded.nonce",(uid,nonce))
    if action in ("sales","playback","archived","salesglobal","intake"):
        label="Archive" if action=="archived" else "Enable"
        off="Restore" if action=="archived" else "Disable"
        rows.append([btn("✅ "+label,"value:"+nonce+":on"),btn("⛔ "+off,"value:"+nonce+":off")])
    if action=="license":rows.append([btn("Suspend rights","value:"+nonce+":off")])
    rows.append([btn("❌ Cancel","s:"+sid if sid else "owner" if owner_chat(uid) else "home")])
    send(call,uid,PROMPTS[action]+"\n/cancel to return.",rows)
def action(db,uid,call,code):
    if code=="noop":return
    if code=="home":home(db,uid,call,keyboard=False);return
    if code.startswith("value:"):
        controls.owner(uid)
        match=re.fullmatch(r"value:([a-f0-9]{16}):(on|off)",code)
        st=db.execute("SELECT s.*,c.nonce FROM native_menu_state s JOIN native_menu_choice c ON c.user_id=s.user_id WHERE s.user_id=? AND s.expires>?",(uid,int(time.time()))).fetchone()
        if not match or not st or st["nonce"]!=match[1] or st["action"] not in ("sales","playback","archived","salesglobal","license","intake") or (st["action"]=="license" and match[2]!="off"):raise ValueError("Setting expired. Open the setting again.")
        input_value(db,uid,call,st,match[2]);return
    if code.startswith("giftstep:"):
        controls.owner(uid)
        return channel_ui.gift_step(db,uid,call,code)
    clear(db,uid)
    if telegram_panels.customer(db,uid,call,code):return
    if code=="stories":library.catalogue(db,uid,uid,call);return
    if code=="search":prompt(db,uid,call,"search");return
    if code=="library" or re.fullmatch(r"library:\d{1,4}",code):
        rows=db.execute("SELECT id,title FROM stories WHERE licensed=1 ORDER BY title").fetchall()
        from store import allowed
        found=[r for r in rows if allowed(db,uid,r["id"])]
        page=int(code.split(":")[1]) if ":" in code else 0
        pages=max(1,(len(found)+5)//6);page=min(page,pages-1)
        rows=compact_rows([("📖 "+r["title"][:36],"story:"+r["id"]) for r in found[page*6:(page+1)*6]])
        nav=[]
        if page:nav.append(btn("◀ Prev","library:"+str(page-1)))
        nav.append(btn(f"{page+1}/{pages}","noop"))
        if page+1<pages:nav.append(btn("Next ▶","library:"+str(page+1)))
        send(call,uid,f"🎧 My Library • {len(found)} stories\n"+("Choose your story." if found else "No active story access yet."),rows+[nav,[btn("🏠 Home","home")]])
        return
    if code=="account":
        send(call,uid,"👤 My Account / எனது கணக்கு",[[btn("My Plan","plan"),btn("Payments","orders")],[btn("Profile & statistics","profile"),btn("Rewards","rewards")],[btn("Plans / Renew","packages"),btn("Alerts","alerts")],[btn("Support","support"),btn("முகப்பு","home")]]);return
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
        send(call,uid,"🔔 Renewal reminders\nNo automatic payment.",[[btn("ON","alert:on"),btn("OFF","alert:off")],[btn("Episode alerts","notices"),btn("Account","account")]]);return
    if code in ("alert:on","alert:off"):
        with db:db.execute("INSERT INTO renewal_preferences VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET enabled=excluded.enabled",(uid,int(code.endswith(":on"))))
        send(call,uid,"Reminder preference saved. Delivery depends on server configuration.",[[btn("Account","account")]]);return
    if code=="support" and owner_chat(uid):action(db,uid,call,"inbox");return
    if code=="support":
        send(call,uid,"💬 Customer Support\nChoose an action.",[[btn("➕ New ticket","ticket"),btn("My tickets","tickets")],[btn("🏠 Home","home")]]);return
    if code=="ticket":prompt(db,uid,call,"ticket");return
    if code=="tickets":
        rows=support.my_tickets(db,uid)
        send(call,uid,"\n\n".join(r["topic"]+" • "+r["state"]+"\n"+r["message"]+"\n"+(r["reply"] or "Awaiting reply") for r in rows[:10]) or "No support tickets.",[[btn("‹ உதவி","support"),btn("முகப்பு","home")]]);return
    if code=="payments" or re.fullmatch(r"paypage:\d{1,4}",code):
        role=review.role(uid,db)
        if role not in ("admin","owner"):raise ValueError("Staff only")
        items=[x for x in review.pending(db,uid) if x["user_id"]!=uid]
        page=int(code.split(":")[1]) if ":" in code else 0
        pages=max(1,(len(items)+5)//6);page=min(page,pages-1)
        rows=[[btn(("Step 2" if x["admin_by"] else "Step 1")+" · "+str(x["stars"])+" Stars · "+x["order_id"][:8],"receipt:"+x["order_id"])] for x in items[page*6:(page+1)*6]]
        nav=[]
        if page:nav.append(btn("◀ Prev","paypage:"+str(page-1)))
        nav.append(btn(f"{page+1}/{pages}","noop"))
        if page+1<pages:nav.append(btn("Next ▶","paypage:"+str(page+1)))
        rows.extend([nav,[btn("🔄 Refresh","payments"),btn("⬅ Back","owner" if role=="owner" else "home")]])
        if role=="owner":rows.append([btn("⚠️ Payment exceptions","exceptions")])
        send(call,uid,f"💰 Payment review queue\n{len(items)} pending receipts (up to 100)\nSelect a receipt to open its current approval card.",rows);return
    if re.fullmatch(r"receipt:[a-f0-9]{32}",code):
        if review.role(uid,db) not in ("admin","owner"):raise ValueError("Staff only")
        order=code.split(":")[1]
        if not any(x["order_id"]==order and x["user_id"]!=uid for x in review.pending(db,uid)):raise ValueError("Receipt unavailable")
        payment_cards.notify(db,order,call,recipient=uid);return
    controls.owner(uid)
    if code=="business":
        send(call,uid,"வணிகம் மற்றும் சேவைகள்",[[btn("Payment reviews","payments"),btn("அறிக்கைகள்","reports")],
            [btn("பரிசுகள்","promotions"),btn("உதவி","inbox")],[btn("AI Studio","studio"),btn("Marketing","marketing")],
            [btn("சேமிப்பிடம்","storage"),btn("செயல் வரலாறு","tasks")],[btn("‹ முகப்பு","owner")]])
        return
    if channel_ui.panel(db,uid,call,code):return
    if provider_hub.panel(db,uid,call,code) or telegram_panels.owner_panel(db,uid,call,code):return
    if native_office.panel(db,uid,call,code):return
    if code=="owner":dashboard(db,uid,call)
    elif code=="new":prompt(db,uid,call,"new")
    elif code=="osearch":prompt(db,uid,call,"osearch")
    elif re.fullmatch(r"seriesq?:\d{1,4}",code):series(db,uid,call,int(code.split(":")[1]),code.startswith("seriesq:"))
    elif re.fullmatch(r"s:[A-Za-z0-9_-]{1,40}",code):detail(db,uid,call,code[2:])
    elif re.fullmatch(r"manage:[A-Za-z0-9_-]{1,40}",code):
        sid=code.split(":")[1]
        record=controls.detail(db,uid,sid)
        def edit(label,key):return btn(label,"e:"+key+":"+sid)
        send(call,uid,record["title"],[[edit("Rename","rename"),edit("Metadata","profile")],
             [edit("Title alias","alias"),edit("Info link","link")],
             [edit("Price","price"),edit("Plan ON/OFF","plan")],
             [edit("Record rights","rights"),edit("License","license")],
             [edit("Sales","sales"),edit("Playback","playback")],
             [edit("Archive / Restore","archived"),btn("Back","s:"+sid)]])
    elif re.fullmatch(r"upload:[A-Za-z0-9_-]{1,40}",code):
        from owner_media_intake import series_target
        sid=code.split(":")[1];title,target=series_target(db,sid)
        remember(db,uid,"ownerupload",sid)
        import gateway
        send(call,uid,"📥 Import files — "+title+"\nSend your authorized, unprotected audio/video files here. Caption: Episode 1 (or matching story + Episode number). Matching audio title and performer metadata also accepted. "+str(gateway.limit()//gateway.MIB)+" MiB limit. Selection lasts 10 minutes. /cancel to finish.",[[btn("⬅ Series","s:"+sid)]])
    elif re.fullmatch(r"gaps:[A-Za-z0-9_-]{1,40}",code):
        from intake_ops import series_summary
        sid=code.split(":",1)[1];controls.detail(db,uid,sid)
        send(call,uid,series_summary(db,uid,sid),[[btn("⬅ Series","s:"+sid)]])
    elif code in ("intakeretry","intakecancel","intakeglobal"):prompt(db,uid,call,code)
    elif code.startswith("e:"):
        _,a,sid=code.split(":",2)
        if a not in ("profile","alias","rename","link","price","plan","route","episodes","rights","license","sales","playback","archived","source","block","visibility","preview","intake"):raise ValueError("Unknown action")
        controls.detail(db,uid,sid);prompt(db,uid,call,a,sid)
    elif code=="storage":
        q=media.review_queue(db,uid)
        from intake_ops import report
        counts=report(db)
        send(call,uid,"📦 Storage & Imports\n"+counts+"\nHeld items: "+str(len(q))+"\n"+("\n".join(str(x["chat"])+"/"+str(x["message"])+" • "+str(x["caption"] or "")[:100]+" • "+str(x["reason"]) for x in q[:10]) or "No held imports.")+"\nSelect a series to configure its archive.",[[btn("📂 Select series","series:0"),btn("⬅ Owner","owner")],[btn("Retry safe failure","intakeretry"),btn("Cancel import","intakecancel")],[btn("Global intake ON/OFF","intakeglobal")]])
    elif code=="exceptions":
        from order_status import exceptions
        rows=exceptions(db,uid)
        send(call,uid,"⚠️ Payment exceptions\n"+("\n".join(x["order_id"]+" · "+str(x["stars"])+" Stars · "+x["state"] for x in rows[:15]) or "No exceptions.")+"\nDo not retry an unconfirmed payment or grant access from a screenshot. Provider reconciliation required.",[[btn("⬅ Reviews","payments"),btn("🏠 Home","home")]])
    elif code=="reports":
        send(call,uid,"Reports\n"+telegram_panels.business_report(db,uid),
             [[btn("Add expense","expense"),btn("Refresh","reports")],[btn("Owner","owner")]])
    elif code=="staff":
        staff=business.staff_map(db)
        send(call,uid,"👥 Staff permissions\n"+("\n".join(str(k)+" • "+", ".join(p for p,v in perms.items() if v) for k,perms in staff.items()) or "No independent staff."),[[btn("Edit staff permissions","staffedit"),btn("⬅ Owner","owner")]])
    elif code=="global":
        send(call,uid,"🎁 Global offers\n"+("\n".join(k+" • "+v["plan"]+" • "+str(v["stars"])+" Stars • "+("ON" if v["enabled"] else "OFF") for kind in ("all","combo") for k,v in business.offers(db,kind).items()) or "No configured offers."),[[btn("Edit offer","globaledit"),btn("⬅ Owner","owner")]])
    elif code=="inbox":
        tickets=support.inbox(db,uid)["tickets"]
        send(call,uid,"💬 Support inbox\n"+("\n\n".join(x["id"]+" • "+x["topic"]+"\n"+x["message"] for x in tickets[:8]) or "No open tickets"),[[btn("Reply to ticket","reply"),btn("⬅ Owner","owner")]])
    elif code=="sales" and bot_only():
        send(call,uid,"Telegram Bot-only · Live payments OFF · Native checkout disabled",[[btn("Owner","owner")]])
    elif code=="sales":
        from miniapp_mode import miniapp_url
        r=db.execute("SELECT value FROM owner_settings WHERE key='payments'").fetchone()
        hard=os.getenv("LIVE_PAYMENTS_ENABLED","false").lower()=="true"
        effective=bool(miniapp_url()) and controls.payments_open(db,hard) and review.configured(db)
        send(call,uid,"⚙️ Sales settings\nOwner switch: "+("ON" if not r or r[0]=="on" else "OFF")+"\nServer payments: "+("ON" if hard else "OFF")+"\nProtected player: "+("Configured" if miniapp_url() else "Not configured")+"\nIndependent reviewer: "+("Configured" if review.configured(db) else "Missing")+"\nEffective checkout: "+("ON (eligible offers only)" if effective else "OFF")+"\nOwner switch cannot override server safety.",[[btn("Change sales switch","salesglobal"),btn("⬅ Owner","owner")]])
    elif code in ("reply","salesglobal","staffedit","globaledit"):prompt(db,uid,call,code)
    else:raise ValueError("Unknown menu action")
def onoff(s):
    if s not in ("on","off"):raise ValueError("Type on or off")
    return s=="on"
def input_value(db,uid,call,state,text):
    a,sid=state["action"],state["story_id"]
    if a=="pickcopy":return channel_ui.pickcopy(db,uid,call,sid,text)
    if a=="giftto":
        return channel_ui.gift(db,uid,call,sid,text)
    if a in ("connect","bulkconnect"):
        return channel_ui.submit(db,uid,call,a,text)
    if telegram_panels.submit(db,uid,call,a,sid,text):return
    if a=="search":clear(db,uid);library.catalogue(db,uid,uid,call,search=text[:150]);return
    parts=[x.strip() for x in text.split("|")]
    if a=="ticket":
        if len(parts)!=2:parts=["other",text.strip()]
        ident=support.ticket(db,uid,*parts);clear(db,uid);send(call,uid,"Ticket created: "+ident);return
    controls.owner(uid)
    if provider_hub.submit(db,uid,call,a,sid,text):return
    if a.startswith("office:"):return native_office.submit(db,uid,call,a[7:],text)
    if a=="osearch":
        query=text[:120]
        with db:db.execute("INSERT INTO native_menu_filter VALUES(?,'owner',?) ON CONFLICT(user_id,scope) DO UPDATE SET query=excluded.query",(uid,query))
        clear(db,uid);series(db,uid,call,0,True);return
    if a=="new" and len(parts)==3:
        sid=media.create_series(db,uid,*parts)
    elif a=="intake":
        from intake_ops import set_enabled
        set_enabled(db,uid,sid,onoff(text))
    elif a=="intakeretry" and len(parts)==2:
        from intake_ops import retry
        retry(db,uid,parts[0],int(parts[1]))
    elif a=="intakecancel" and len(parts)==2:
        from intake_ops import cancel
        cancel(db,uid,parts[0],int(parts[1]))
    elif a=="intakeglobal":
        from intake_ops import set_global
        set_global(db,uid,onoff(text))
    elif a=="rename":controls.update(db,uid,sid,"title",text)
    elif a=="link":controls.update(db,uid,sid,"public_link","" if text=="clear" else text)
    elif a=="price" and len(parts)==3:review.set_package(db,uid,sid,parts[0],int(parts[1]),int(parts[2]))
    elif a=="plan" and len(parts)==2:controls.set_plan(db,uid,sid,parts[0],onoff(parts[1]))
    elif a=="route" and len(parts)==2:media.set_route(db,uid,sid,"" if parts[0]=="common" else parts[0],parts[1],call)
    elif a=="source" and len(parts)==4:media.set_source(db,uid,sid,parts[0],parts[1],parts[2],onoff(parts[3]),call)
    elif a=="block" and len(parts)==3:controls.block(db,uid,sid,int(parts[0]),onoff(parts[1]),parts[2])
    elif a=="visibility" and len(parts)==4:
        if parts[2] not in ("hide","restore"):raise ValueError("Choose hide or restore")
        media.hide_episode(db,uid,sid,parts[0],int(parts[1]),parts[2]=="hide",parts[3])
    elif a=="preview" and len(parts)==3:support.set_preview(db,uid,sid,parts[0],int(parts[1]),onoff(parts[2]))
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
    elif a=="salesglobal":
        if bot_only() and onoff(text):raise ValueError("Native checkout is disabled")
        controls.set_payments(db,uid,onoff(text))
    elif a=="staffedit" and len(parts)==4:business.set_staff(db,uid,int(parts[0]),dict(zip(("review","pricing","reports"),map(onoff,parts[1:]))))
    elif a=="globaledit" and len(parts)==6:business.set_offer(db,uid,parts[0],parts[1],parts[2],int(parts[3]),[x.strip() for x in parts[4].split(",") if x.strip()],onoff(parts[5]))
    else:raise ValueError("Invalid input. Follow the format above.")
    clear(db,uid);send(call,uid,"✅ Saved successfully.")
    if sid:detail(db,uid,call,sid)
    else:dashboard(db,uid,call)
KEYS={"👤 Account":"account","/account":"account","🏠 Home":"home","📚 Stories":"stories","🔎 Search":"search","🎧 My Library":"library","💳 My Plan":"plan","🧾 My Payments":"orders","🎁 Packages":"packages","🔔 Alerts":"alerts","💬 Support":"support","⚙️ Owner Panel":"owner","➕ New Series":"new","📂 Manage Series":"series:0","📦 Storage":"storage","💰 Payments":"payments","📊 Reports":"reports","/menu":"home","/owner":"owner","/support":"support","/manage":"series:0","/payments":"payments","/home":"home","/cancel":"home"}
KEYS.update({"/channels":"channels","/integrations":"integrations","/dealers":"dealers","/passes":"passes","/my_library":"library","/stories":"stories","/myplan":"plan","/storage":"storage"})
KEYS.update({"📚 கதைகள்":"stories","🔎 தேடல்":"search","🎧 என் நூலகம்":"library",
             "💳 சந்தா":"plan","🏠 முகப்பு":"home","👤 கணக்கு":"account"})
def message(db,uid,chat,text,call):
    if type(uid)!=int or uid<=0 or uid!=chat:return False
    if not isinstance(text,str) or not text.strip():return False
    text=text.strip()
    code="home" if text=="/start" or text.startswith("/start ") else KEYS.get(text)
    if code=="search" and owner_chat(uid):code="osearch"
    try:
        if code=="home" and (text.split()[0] in ("/start","/menu")):
            home(db,uid,call,keyboard=True);return True
        if code:action(db,uid,call,code);return True
        if text.startswith("/"):clear(db,uid);return False
        state=db.execute("SELECT * FROM native_menu_state WHERE user_id=? AND expires>?",(uid,int(time.time()))).fetchone()
        if state:input_value(db,uid,call,state,text);return True
        if db.execute("SELECT 1 FROM native_menu_state WHERE user_id=?",(uid,)).fetchone():
            clear(db,uid);send(call,uid,"Request expired. Open the menu again.",[[btn("🏠 Home","home")]]);return True
    except (ValueError,TypeError,OverflowError) as e:
        send(call,uid,str(e)[:350] if isinstance(e,ValueError) and not isinstance(e,json.JSONDecodeError) and "invalid literal" not in str(e) else "தகவலைச் சரிபார்த்து மீண்டும் அனுப்பவும்.",[[btn("ரத்து செய்","home")]])
        return True
    except (sqlite3.Error,OSError,RuntimeError):send(call,uid,"Request could not be completed. Please reopen the menu.");return True
    return False
def callback(db,q,call):
    code=q.get("data","")
    if not isinstance(code,str) or not code.startswith("nav:"):return False
    uid=q.get("from",{}).get("id");chat=q.get("message",{}).get("chat",{})
    if type(uid)!=int or uid<=0 or chat.get("type")!="private" or chat.get("id")!=uid:
        call("answerCallbackQuery",callback_query_id=q["id"],text="Private chat only");return True
    try:call("answerCallbackQuery",callback_query_id=q["id"])
    except urllib.error.HTTPError as e:
        if e.code==400:return True
        raise
    try:action(db,uid,edit_panel(call,q,uid),code[4:])
    except (ValueError,TypeError,OverflowError) as e:send(call,uid,str(e)[:350],[[btn("முகப்பு","home")]])
    except (sqlite3.Error,OSError,RuntimeError):send(call,uid,"Request could not be completed. Please reopen the menu.")
    return True
def register_commands(call):
    commands=[{"command":a,"description":b} for a,b in [("start","Main menu"),("menu","Show buttons"),("library","Browse stories"),("my_library","My active stories"),("myplan","Subscription status"),("myorders","Payment history"),("support","Customer support"),("whoami","My Telegram ID and role"),("cancel","Cancel current action")]]
    call("setMyCommands",commands=commands,scope={"type":"all_private_chats"})
    from business_controls import bootstrap
    owner,_=bootstrap()
    if owner:call("setMyCommands",commands=commands+[{"command":"channels","description":"சேனல்கள் மற்றும் வரலாறு"},{"command":"integrations","description":"File Copy and SavePro"},{"command":"dealers","description":"Dealer centre"},{"command":"passes","description":"Courtesy passes"},{"command":"storage","description":"Storage and intake"},{"command":"owner","description":"Owner dashboard"},{"command":"manage","description":"Manage series"},{"command":"payments","description":"Payment reviews"}],scope={"type":"chat","chat_id":owner})
