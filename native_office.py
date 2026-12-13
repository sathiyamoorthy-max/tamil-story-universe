"""Owner-only Telegram controls using the same audited services as the optional web panel."""
import datetime
import re
import sqlite3
import time
import dealers
import media_passes
import owner_controls
import telegram_vault

PROMPTS = {
    "register": "முதலில் series → Source mapping அமைக்கவும்.\nChannel ID | dealer ID | பெயர் | interface | rights start UTC | expiry UTC\nExample: -100123 | d1 | Studio | channel | 2026-01-01 | 2027-01-01\nExpiry date is exclusive. Interfaces: channel, file-copy, save-pro, export.",
    "map": "Channel ID | Story ID | provider story ID | language | edition\nExample: -100123 | STORY | book1 | ta | original",
    "change": "Channel ID | active / paused / archived / revoked\nRevocation is permanent. For revocation append | CONFIRM REVOKE",
    "snapshot": "முழுப் பட்டியலையும் மாற்றும். அங்கீகரிக்கப்பட்ட, பாதுகாப்புத் தடையற்ற உள்ளடக்கம் மட்டும்.\nFirst line: Channel ID | next sequence | CONFIRM REPLACE\nEach following line: provider ID | language | edition | audio/video | regular/advance | quality 0-100 | complete/partial | episodes\nExample: book1 | ta | original | audio | regular | 90 | complete | 1-5,9",
    "compare": "Story ID | audio/video | first | last (up to 100 episodes)",
    "grant": "இலவச அனுமதி மட்டும். Payment approval அல்ல.\nUnique reference | Telegram user ID | Story ID | regular/audio/video/advance | days (1–365) | CONFIRM GIFT",
    "revoke": "Courtesy reference | CONFIRM REVOKE\nPaid grants cannot be revoked here.",
    "early": "Story ID | audio/video | episode | public release UTC date YYYY-MM-DD",
    "pricing": "Story ID | audio/video/advance | weekly/monthly/yearly/lifetime | INR reference | Stars | on/off\nDoes not enable checkout.",
}


def date(value):
    return int(datetime.datetime.strptime(value,"%Y-%m-%d").replace(tzinfo=datetime.timezone.utc).timestamp())


def panel(db, uid, call, code):
    from native_menu import send, btn, prompt
    owner_controls.owner(uid)
    if code.startswith("office:") and code[7:] in PROMPTS:
        prompt(db,uid,call,"office:"+code[7:])
        return True
    if code=="passes":
        rows = db.execute("""SELECT p.id,g.user_id,g.story_id,g.expires FROM courtesy_passes p
                        JOIN grants g USING(charge) WHERE revoked=0 AND expires>? ORDER BY expires LIMIT 10""",
                          (int(time.time()),)).fetchall()
        summary = "\n".join(f"{ref} · {user} · {scope} · {time.strftime('%Y-%m-%d',time.gmtime(end))} UTC"
                            for ref,user,scope,end in rows)
        send(call,uid,"🎫 இலவச அனுமதிகள் · அடுத்து முடியும் 10\n"+(summary or "No active courtesy passes"),
             [[btn("Grant gift","office:grant"),btn("Revoke gift","office:revoke")],
              [btn("Advance date","office:early"),btn("Media pricing","office:pricing")],
              [btn("⬅ Owner","owner")]])
        return True
    match = re.fullmatch(r"dealers(?::([0-9]{1,6}))?",code)
    if not match:
        return False
    page = int(match[1] or 0)
    data = db.execute("""SELECT s.*,d.name FROM dealer_sources s JOIN dealers d ON d.id=s.dealer
                        ORDER BY s.chat LIMIT 6 OFFSET ?""",(page*5,)).fetchall()
    common,_ = telegram_vault.config()
    lines = ["🤝 Dealer centre · தரகர் மையம்", "Telegram vault "+("ON" if common else "OFF · configure private storage")]
    for row in data[:5]:
        state = row["state"]
        if state=="active":
            try:
                dealers.active(db,row["chat"])
            except ValueError:
                state="rights inactive"
        names = [r[0] for r in db.execute("SELECT provider_id FROM dealer_titles WHERE dealer=? ORDER BY provider_id LIMIT 3",
                                         (row["dealer"],))]
        until = time.strftime("%Y-%m-%d",time.gmtime(row["expires"]))
        lines.append(f"{row['name']} · {row['chat']} · {state} · {until} UTC\n{row['interface']} · seq {row['checkpoint']} · "+", ".join(names))
    if not data:
        lines.append("No sources here. Series → Source mapping → Register.")
    buttons = [[btn("Register","office:register"),btn("Map title","office:map")],
               [btn("Change state","office:change"),btn("Full snapshot","office:snapshot")],
               [btn("Compare","office:compare"),btn("Storage","storage")]]
    nav = []
    if page:
        nav.append(btn("◀ Prev","dealers:"+str(page-1)))
    if len(data)>5:
        nav.append(btn("Next ▶","dealers:"+str(page+1)))
    buttons.append(nav+[btn("⬅ Owner","owner")])
    send(call,uid,"\n\n".join(lines),buttons)
    return True


def fields(line, count):
    values = [x.strip() for x in line.split("|")]
    if len(values)!=count or not all(values):
        raise ValueError("Check all fields and confirmation text.")
    return values


def apply(db, uid, op, text):
    owner_controls.owner(uid)
    if op=="register":
        chat,ident,name,interface,start,end = fields(text,6)
        dealers.register(db,uid,dict(chat=chat,dealer=ident,name=name,interface=interface,
                                     valid_from=date(start),expires=date(end)))
    elif op=="map":
        chat,sid,provider,lang,edition = fields(text,5)
        dealers.mapping(db,uid,dict(chat=chat,sid=sid,provider_id=provider,language=lang,edition=edition))
    elif op=="change":
        chat,state = fields(text.removesuffix("| CONFIRM REVOKE"),2)
        if state=="revoked" and not text.endswith("| CONFIRM REVOKE"):
            raise ValueError("Explicit confirmation required")
        dealers.change(db,uid,chat,state)
    elif op=="snapshot":
        header,*lines = text.splitlines()
        chat,seq,confirm = fields(header,3)
        if not lines or confirm!="CONFIRM REPLACE":
            raise ValueError("Confirm replacement of the entire authorized catalogue")
        items=[]
        for line in lines:
            provider,lang,edition,kind,release,quality,complete,episodes = fields(line,8)
            if complete not in ("complete","partial"):
                raise ValueError("Use complete or partial")
            items.append(dict(provider_id=provider,language=lang,edition=edition,kind=kind,release=release,
                              quality=int(quality),complete=complete=="complete",episodes=episodes))
        count=dealers.publish(db,chat,dict(source=chat,sequence=int(seq),authorized=True,protected=False,
                                         created=int(time.time()),items=items),actor=uid)
        return f"Stored {count} catalogue entries. Media still requires authorized intake."
    elif op=="compare":
        sid,kind,first,last = fields(text,4)
        if int(last)-int(first)>=100:
            raise ValueError("Choose up to 100 episodes")
        report = dealers.compare(db,uid,sid,kind,int(first),int(last))
        return "\n".join(k+" · "+str(v) for k,v in report.items() if v) or "No records"
    elif op=="grant":
        ref,user,sid,kind,days,confirm = fields(text,6)
        if confirm!="CONFIRM GIFT" or not 0<int(user)<2**52:
            raise ValueError("Confirm a valid Telegram gift")
        media_passes.courtesy(db,uid,dict(operation=op,reference=ref,user_id=int(user),sid=sid,
                                          kind=kind,days=int(days)))
    elif op=="revoke":
        ref,confirm = fields(text,2)
        if confirm!="CONFIRM REVOKE":
            raise ValueError("Confirm gift revocation")
        media_passes.courtesy(db,uid,dict(operation=op,reference=ref))
    elif op=="early":
        sid,kind,n,opens = fields(text,4)
        media_passes.window(db,uid,dict(sid=sid,kind=kind,number=int(n),opens=date(opens)))
    elif op=="pricing":
        sid,kind,plan,inr,stars,enabled = fields(text,6)
        if enabled not in ("on","off"):
            raise ValueError("Use on or off")
        media_passes.price(db,uid,dict(sid=sid,kind=kind,plan=plan,rupees=int(inr),stars=int(stars),enabled=enabled=="on"))
    else:
        raise ValueError("Unknown control")
    return "✅ Saved"


def submit(db,uid,call,op,text):
    from native_menu import clear, send, btn
    try:
        result=apply(db,uid,op,text)
    except sqlite3.IntegrityError:
        raise ValueError("Duplicate reference or conflicting mapping") from None
    clear(db,uid)
    target = "passes" if op in ("grant","revoke","early","pricing") else "dealers"
    send(call,uid,result,[[btn("⬅ Back",target),btn("Owner","owner")]])
