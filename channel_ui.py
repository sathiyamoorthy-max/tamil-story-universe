"""Telegram-only channel management. No account login or credentials in chat."""
import re
import time

import channel_sync as sync
import owner_controls as controls


def back():
    from native_menu import btn
    return [[btn("‹ சேனல்கள்","channels"),btn("🏠 முகப்பு","home")]]


def connections(db,uid,call,batch):
    from native_menu import btn,send
    controls.owner(uid)
    rows=db.execute("SELECT * FROM channel_connections WHERE batch=? AND actor=? ORDER BY rowid",(batch,uid)).fetchall()
    if not rows:raise ValueError("இந்தப் பட்டியல் இல்லை.")
    links,key=sync.pending(db,uid,batch)
    waiting=sum(r["state"]=="waiting" for r in rows)
    failed=[r["source"] for r in rows if r["state"]=="failed"]
    text=f"சேனல்கள் {len(rows)} · காத்திருப்பு {waiting} · ஆய்வு தேவை {len(failed)}\n"
    buttons=[]
    if failed:text+="அணுகல் அல்லது mapping சரிபார்க்கவும்\n"+", ".join(failed[:6])+"\n"
    if links:
        text+="\nபின்வரும் சேனல்களின் கதைகள், பதிவுகள் மற்றும் அட்டைப் படங்களைச் சேமித்து வழங்க உரிமை இருந்தால் மட்டும் உறுதிப்படுத்தவும்.\n"
        text+="\n".join(r["title"][:12]+" "+r["chat"] for r in links)
        if not waiting:buttons.append([btn(f"உரிமை உள்ளது · {len(links)}",f"rightsok:{batch}:{key}")])
    if len(rows)==1 and not links and rows[0]["chat"]:
        return detail(db,uid,call,rows[0]["chat"])
    buttons.append([btn("↻ புதுப்பி","batch:"+batch),btn("இணைப்புகள்","channels:0")])
    send(call,uid,text,buttons+back())


def submit(db,uid,call,action,text):
    from native_menu import clear
    controls.owner(uid)
    batch=sync.submit(db,uid,text,action=="bulkconnect")
    clear(db,uid)
    if action=="connect":sync.connect_next(db,call,batch)
    connections(db,uid,call,batch)


def detail(db,uid,call,chat,note=""):
    from native_menu import btn,send
    controls.owner(uid)
    link=sync.source(db,chat)
    if not link:raise ValueError("இணைப்பு இல்லை.")
    if link["state"]=="permission":return connections(db,uid,call,link["batch"])
    progress=("பட்டியல் முடிந்தது" if link["finished"] else
              "படிக்கிறது" if link["checked"] else "வரலாற்று reader காத்திருக்கிறது")
    lines=[link["title"],link["state"]+" · "+progress,
           f"பார்த்த செய்திகள் {link['scanned']} · ID {link['cursor']} / {link['ceiling'] or '…'}"]
    if link["checked"]:
        lines.append("கடைசி சோதனை "+time.strftime("%Y-%m-%d %H:%M UTC",time.gmtime(link["checked"])))
    if link["issue"]:lines.append(link["issue"])
    if not link["finished"] or link["issue"]:lines.append("கணக்கு இன்னும் உறுதியாகவில்லை.")
    for kind,label in (("audio","🎧 Audio"),("video","🎬 Video")):
        data=sync.inventory(db,uid,chat,kind)
        lines.append(f"\n{label} · கடைசி {data['latest'] or '—'}")
        lines.append(f"கண்டவை {data['detected']} · தனி எண்கள் {data['indexed']} · நகல் {data['duplicates']} · ஆய்வு {data['held']}")
        lines.append(f"சேமித்தவை {data['imported']} · இயக்கத் தகுதி {data['playable']} · இடைவெளி {data['missing']}")
        if data["gaps"]:lines.append("முதல் இடைவெளிகள் "+", ".join(data["gaps"]))
    lines.append("\nசந்தா மற்றும் உரிமை சரிபார்த்த பிறகே கோப்பு கிடைக்கும்.")
    if note:lines.append(note)
    buttons=[[btn("↻ புதுப்பி","channel:"+chat),btn("Sync Now","chsync:"+chat)]]
    if link["state"]=="ready":
        buttons.extend([[btn("File Copy","import:file-copy:"+chat),btn("SavePro","import:save-pro:"+chat)],
                        [btn("இடைநிறுத்து","chpause:"+chat),btn("ரத்து செய்","chcancel:"+chat)]])
    else:buttons.append([btn("மீண்டும் தொடங்கு","chresume:"+chat)])
    buttons.extend([[btn("மீள்முயற்சி","chretry:"+chat),btn("பணிகள்","jobs:"+chat)],
                    [btn("கதை","s:"+link["sid"]),btn("‹ இணைப்புகள்","channels:0")]])
    send(call,uid,"\n".join(lines),buttons+back())


def panel(db,uid,call,code):
    from native_menu import btn,send,remember
    controls.owner(uid)
    if m:=re.fullmatch(r"giftto:([A-Za-z0-9_-]{1,40})",code):
        controls.detail(db,uid,m[1])
        remember(db,uid,"giftto",m[1])
        send(call,uid,"அனுமதி பெற வேண்டியவரின் Telegram ID எண்ணை அனுப்பவும்.",
             [[btn("ரத்து செய்","s:"+m[1]),btn("முகப்பு","home")]])
    elif code=="channels":
        send(call,uid,"📡 சேனல்கள்\nசேனலை இணைத்து பழைய பகுதிகளையும் புதிய பதிவுகளையும் பாருங்கள்.",
             [[btn("Connect Channel","connect"),btn("Bulk Connect","bulkconnect")],
              [btn("Connected Channels","channels:0"),btn("Sync Now","syncchannels")],
              [btn("Task History","jobs"),btn("முகப்பு","home")]])
    elif code in ("connect","bulkconnect"):
        remember(db,uid,code)
        sources=[]
        if code=="connect":
            sources=[[btn("✓ "+c,"known:"+c)] for c, in db.execute("""SELECT chat FROM managed_publisher_sources
                WHERE enabled=1 AND chat NOT IN (SELECT chat FROM channel_links) ORDER BY chat LIMIT 6""")]
        send(call,uid,("ஒரு சேனலின் ID அல்லது t.me செய்தி இணைப்பை அனுப்புங்கள்." if code=="connect" else
              "100 சேனல்கள் வரை, ஒவ்வொரு வரியிலும் ஒரு ID அல்லது t.me செய்தி இணைப்பு.")+
             "\nBot-க்கு admin அனுமதி தேவை. OTP அல்லது password அனுப்ப வேண்டாம்.",
             sources+[[btn("ரத்து செய்","channels"),btn("முகப்பு","home")]])
    elif m:=re.fullmatch(r"known:(-100\d+)",code):
        submit(db,uid,call,"connect",m[1])
    elif m:=re.fullmatch(r"batch:([a-f0-9]{12})",code):
        connections(db,uid,call,m[1])
    elif m:=re.fullmatch(r"rightsok:([a-f0-9]{12}):([a-f0-9]{16})",code):
        sync.authorize(db,uid,m[1],m[2])
        connections(db,uid,call,m[1])
    elif m:=re.fullmatch(r"channels:(\d{1,5})(?::(file-copy|save-pro))?",code):
        page=int(m[1])
        listing=db.execute("SELECT * FROM channel_links ORDER BY title,chat LIMIT 7 OFFSET ?",(page*6,)).fetchall()
        rows=[[btn(f"{r['title'][:30]} · {r['state']}",("import:"+m[2]+":" if m[2] and r["state"]=="ready" else "channel:")+r["chat"])] for r in listing[:6]]
        nav=[]
        suffix=":"+m[2] if m[2] else ""
        if page:nav.append(btn("‹ முன்",f"channels:{page-1}"+suffix))
        if len(listing)>6:nav.append(btn("அடுத்து ›",f"channels:{page+1}"+suffix))
        if nav:rows.append(nav)
        send(call,uid,"இணைக்கப்பட்ட சேனல்கள்" if rows else "இன்னும் சேனல்கள் இல்லை.",
             rows+[[btn("＋ இணைக்க","connect"),btn("பணிகள்","jobs")]]+back())
    elif code=="syncchannels":
        with db:
            count=db.execute("UPDATE channel_links SET due=0 WHERE state='ready'").rowcount
        send(call,uid,f"புதிய பதிவுகளைச் சரிபார்க்க {count} சேனல்கள். Reader இயங்க வேண்டும்.",back())
    elif m:=re.fullmatch(r"(channel|chpause|chresume|chcancel|chretry|chsync):(-100\d+)",code):
        if m[1]!="channel":sync.control(db,uid,m[2],m[1][2:])
        detail(db,uid,call,m[2])
    elif m:=re.fullmatch(r"pickcopy:(file-copy|save-pro):(-100\d+):(audio|video)",code):
        adapter,chat,kind=m.groups()
        sync.active(db,sync.source(db,chat))
        remember(db,uid,"pickcopy",code)
        send(call,uid,f"{kind} · ஒரு எண் அல்லது 10 பகுதிகள் வரை அனுப்பவும். உதாரணம் 505 அல்லது 11-20. அனுப்பியதும் தகுதியானவை வரிசையில் சேரும்.",
             [[btn("ரத்து செய்","channel:"+chat),btn("முகப்பு","home")]])
    elif m:=re.fullmatch(r"import:(file-copy|save-pro):(-100\d+)(?::(audio|video))?",code):
        adapter,chat,kind=m.groups()
        if kind:
            count=sync.start(db,uid,chat,adapter,kind)
            detail(db,uid,call,chat,f"புதிதாக வரிசையில் {count} · {kind}" if count else
                   "புதிய தகுதியான பகுதிகள் இல்லை. அளவு, அனுமதி, இரட்டைப் பதிவுகளைச் சரிபார்க்கவும்.")
        else:
            link=sync.source(db,chat)
            sid=sync.active(db,link)
            target=sync.destination(db,chat,sid)
            send(call,uid,("File Copy" if adapter=="file-copy" else "SavePro")+f" · {link['title']}\nசேமிப்பிடம் {target}\n"
                 "அடுத்த 10 சரிபார்க்கக்கூடிய பகுதிகள் மட்டும். பாதுகாக்கப்பட்ட பதிவுகளை ஏற்காது.",
                 [[btn("தொடங்கு · Audio",code+":audio"),btn("தொடங்கு · Video",code+":video")],
                  [btn("தேர்வு · Audio",f"pickcopy:{adapter}:{chat}:audio"),btn("தேர்வு · Video",f"pickcopy:{adapter}:{chat}:video")],
                  [btn("சேமிப்பிடம் மாற்று","e:route:"+sid),btn("‹ திரும்பு","channel:"+chat)]]+back())
    elif m:=re.fullmatch(r"jobs(?::(-100\d+))?",code):
        chat=m[1]
        rows=db.execute("""SELECT adapter,kind,number,state,issue FROM channel_jobs
            WHERE (? IS NULL OR chat=?) ORDER BY id DESC LIMIT 12""",(chat,chat)).fetchall()
        counts=db.execute("SELECT state,count(*) FROM channel_jobs WHERE (? IS NULL OR chat=?) GROUP BY state",(chat,chat))
        lines=["பணிகள் · Task History"," · ".join(f"{k} {n}" for k,n in counts)]
        lines.extend(f"{a} · {k} {n} · {s} {i}" for a,k,n,s,i in rows)
        batches=db.execute("""SELECT batch,count(*),sum(state='waiting') FROM channel_connections
            WHERE actor=? GROUP BY batch ORDER BY max(rowid) DESC LIMIT 6""",(uid,))
        buttons=[[btn(f"இணைப்புகள் {n} · காத்திருப்பு {q}","batch:"+b)] for b,n,q in batches]
        if chat:buttons.insert(0,[btn("‹ திரும்பு","channel:"+chat)])
        send(call,uid,"\n".join(lines),buttons+[[btn("↻ புதுப்பி",code),btn("புதிய பதிவுகள்","queue:0")]]+back())
    else:return False
    return True

def pickcopy(db,uid,call,code,text):
    from native_menu import clear
    controls.owner(uid)
    _,adapter,chat,kind=code.split(":")
    interval=re.fullmatch(r"([1-9][0-9]{0,6})(?:\s*[-–]\s*([1-9][0-9]{0,6}))?",text.strip())
    if not interval:raise ValueError("எண் அல்லது வரம்பை அனுப்பவும். உதாரணம் 505 அல்லது 11-20.")
    low,high=int(interval[1]),int(interval[2] or interval[1])
    count=sync.start(db,uid,chat,adapter,kind,interval=(low,high))
    clear(db,uid)
    detail(db,uid,call,chat,f"{kind} · {low}–{high} · புதிதாக வரிசையில் {count}")


def gift(db,uid,call,sid,text):
    import time,secrets
    from native_menu import btn,send,clear
    controls.owner(uid)
    if not re.fullmatch("[1-9][0-9]{0,15}",text) or int(text)>=2**52:raise ValueError("Telegram ID எண்ணைச் சரிபார்க்கவும்.")
    record=controls.detail(db,uid,sid)
    if not record["licensed"] or record["archived"]:raise ValueError("உரிமம் உள்ள செயலில் இருக்கும் கதையைத் தேர்ந்தெடுக்கவும்.")
    clear(db,uid)
    key=secrets.token_hex(6)
    with db:db.execute("INSERT INTO native_gift_form VALUES(?,?,?,?,?)",(uid,key,sid,int(text),int(time.time())+600))
    send(call,uid,record["title"]+" · "+text+"\nஎந்த வகை அனுமதி?",
         [[btn(k,"giftstep:"+key+":"+k) for k in pair] for pair in (("audio","video"),("regular","advance"))]+
         [[btn("ரத்து செய்","home")]])


def gift_step(db,uid,call,code):
    import time,media_passes
    from native_menu import btn,send,clear
    controls.owner(uid)
    m=re.fullmatch(r"giftstep:([0-9a-f]{12}):(regular|audio|video|advance)(?::(1|7|30|365)(:yes)?)?",code)
    if not m:raise ValueError("Invalid selection")
    key,kind,days,confirm=m.groups()
    form=db.execute("SELECT * FROM native_gift_form WHERE actor=? AND nonce=? AND expires>?",(uid,key,int(time.time()))).fetchone()
    if not form:raise ValueError("தேர்வு காலாவதியானது.")
    sid,recipient=form["sid"],form["recipient"]
    story=controls.detail(db,uid,sid)
    if not story["licensed"] or story["archived"]:raise ValueError("கதை கிடைக்கவில்லை.")
    if confirm:
        media_passes.courtesy(db,uid,dict(operation="grant",reference="menu-"+key,user_id=recipient,sid=sid,kind=kind,days=int(days)))
        clear(db,uid)
        return send(call,uid,"இலவச அனுமதி வழங்கப்பட்டது.",[[btn("அனுமதிகள்","passes"),btn("முகப்பு","home")]])
    rows=([[btn("உறுதி செய்",code+":yes")]] if days else
          [[btn(str(n)+" நாட்கள்",code+":"+str(n)) for n in pair] for pair in ((1,7),(30,365))])
    send(call,uid,f"{story['title']} · {recipient} · {kind}\n"+(days+" நாட்கள் இலவச அனுமதி" if days else "காலத்தைத் தேர்வு செய்யவும்."),
         rows+[[btn("ரத்து செய்","home")]])
