"""Persistent owner controls. Archive is reversible; never deletes media or purchase history."""
import os,re,time,json,unicodedata
from chat_protection import protect_for
from urllib.parse import urlsplit
def init_controls(db):
    from business_controls import init_business
    init_business(db)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS story_controls(story_id TEXT PRIMARY KEY REFERENCES stories(id),archived INTEGER NOT NULL DEFAULT 0,sales INTEGER NOT NULL DEFAULT 1,playback INTEGER NOT NULL DEFAULT 1,public_link TEXT NOT NULL DEFAULT '',managed_packages INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS story_title_aliases(story_id TEXT REFERENCES stories(id),alias TEXT NOT NULL,PRIMARY KEY(story_id,alias));
    CREATE TABLE IF NOT EXISTS story_user_blocks(story_id TEXT REFERENCES stories(id),user_id INTEGER NOT NULL,reason TEXT NOT NULL,PRIMARY KEY(story_id,user_id));
    CREATE TABLE IF NOT EXISTS owner_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS owner_audit(id INTEGER PRIMARY KEY,actor INTEGER NOT NULL,action TEXT NOT NULL,scope TEXT NOT NULL,detail TEXT NOT NULL,created INTEGER NOT NULL);
    """)
def owner(uid):
    from payment_review import role
    if role(uid)!="owner":raise ValueError("Owner only")
def audit(db,uid,action,scope,detail):
    db.execute("INSERT INTO owner_audit(actor,action,scope,detail,created) VALUES(?,?,?,?,?)",(uid,action,scope,json.dumps(detail,ensure_ascii=False),int(time.time())))
def ensure(db,sid):
    if not db.execute("SELECT 1 FROM stories WHERE id=?",(sid,)).fetchone():raise ValueError("Unknown series")
    db.execute("INSERT OR IGNORE INTO story_controls(story_id) VALUES(?)",(sid,))
def row(db,sid):
    r=db.execute("SELECT * FROM story_controls WHERE story_id=?",(sid,)).fetchone()
    return dict(r) if r else {"story_id":sid,"archived":0,"sales":1,"playback":1,"public_link":"","managed_packages":0}
def sale_open(db,sid):
    r=row(db,sid)
    return bool(r["sales"] and not r["archived"] and r["playback"])
def playback_open(db,uid,sid):
    return bool(row(db,sid)["playback"] and not db.execute("SELECT 1 FROM story_user_blocks WHERE story_id=? AND user_id=?",(sid,uid)).fetchone())
def payments_open(db,hard_enabled):
    from miniapp_mode import bot_only
    if bot_only() or not hard_enabled:return False
    r=db.execute("SELECT value FROM owner_settings WHERE key='payments'").fetchone()
    return not r or r[0]=="on"
def set_payments(db,uid,enabled):
    owner(uid)
    if type(enabled)!=bool:raise ValueError("Expected on/off")
    with db:
        db.execute("INSERT INTO owner_settings VALUES('payments',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",("on" if enabled else "off",))
        audit(db,uid,"payments","global",enabled)
def update(db,uid,sid,field,value):
    owner(uid)
    with db:
        db.execute("BEGIN IMMEDIATE");ensure(db,sid)
        if field=="title":
            if not isinstance(value,str) or not 1<=len(value.strip())<=120 or any(ord(c)<32 for c in value):raise ValueError("Title must contain 1–120 characters")
            value=unicodedata.normalize("NFKC",value.strip())
            old=db.execute("SELECT title FROM stories WHERE id=?",(sid,)).fetchone()[0]
            if any(unicodedata.normalize("NFKC",x[0]).casefold()==value.casefold() for x in db.execute("SELECT title FROM stories WHERE id<>?",(sid,))):raise ValueError("Title already in use")
            db.execute("INSERT OR IGNORE INTO story_title_aliases VALUES(?,?)",(sid,old))
            db.execute("UPDATE stories SET title=? WHERE id=?",(value,sid))
        elif field in ("archived","sales","playback"):
            if type(value)!=bool:raise ValueError("Expected on/off")
            db.execute("UPDATE story_controls SET "+field+"=? WHERE story_id=?",(int(value),sid))
        elif field=="public_link":
            # Public information channels only, never private invites, bot checkout or vault links.
            if not isinstance(value,str) or (value and not re.fullmatch(r"https://t\.me/[A-Za-z][A-Za-z0-9_]{4,31}",value)):raise ValueError("Use a public https://t.me/channel_name or empty value")
            if value and value.lower().endswith("bot"):raise ValueError("Bot links not allowed")
            db.execute("UPDATE story_controls SET public_link=? WHERE story_id=?",(value,sid))
        elif field=="alias":
            if not isinstance(value,str) or not 1<=len(value.strip())<=120 or any(ord(c)<32 for c in value):
                raise ValueError("Alias must contain 1–120 characters")
            from customer_experience import fold
            value=unicodedata.normalize("NFKC",value.strip())
            aliases=db.execute("""SELECT title FROM stories WHERE id<>?
                                  UNION SELECT alias FROM story_title_aliases WHERE story_id<>?""",(sid,sid))
            if any(fold(row[0])==fold(value) for row in aliases):
                raise ValueError("Alias is assigned to another story")
            db.execute("INSERT OR IGNORE INTO story_title_aliases VALUES(?,?)",(sid,value))
        elif field=="profile":
            if not isinstance(value,dict) or value.get("status") not in ("unknown","ongoing","completed"):
                raise ValueError("Choose unknown, ongoing or completed")
            description=value.get("description")
            if not isinstance(description,str) or len(description)>2000:
                raise ValueError("Description must contain at most 2,000 characters")
            db.execute("""INSERT INTO story_profiles VALUES(?,?,?)
                          ON CONFLICT(story_id) DO UPDATE SET status=excluded.status,description=excluded.description""",
                       (sid,value["status"],description.strip()))
            value={"status":value["status"],"description_updated":True}
        elif field in ("author","studio","genre"):
            if not isinstance(value,str) or len(value.strip())>120 or any(ord(c)<32 for c in value):
                raise ValueError("Metadata must contain at most 120 characters")
            value=value.strip()
            db.execute(f"UPDATE stories SET {field}=? WHERE id=?",(value or None,sid))
        else:raise ValueError("Unknown control")
        audit(db,uid,field,sid,value)
def set_plan(db,uid,sid,plan,enabled):
    owner(uid)
    if plan not in ("weekly","monthly","yearly","lifetime") or type(enabled)!=bool:raise ValueError("Invalid plan control")
    with db:
        db.execute("BEGIN IMMEDIATE");ensure(db,sid)
        if not db.execute("SELECT 1 FROM series_packages WHERE story_id=? AND plan=?",(sid,plan)).fetchone():raise ValueError("Set plan price first")
        db.execute("UPDATE series_packages SET enabled=? WHERE story_id=? AND plan=?",(int(enabled),sid,plan))
        db.execute("UPDATE story_controls SET managed_packages=1 WHERE story_id=?",(sid,))
        audit(db,uid,"plan_enabled",sid,{"plan":plan,"enabled":enabled})
def block(db,uid,sid,customer,enabled,reason):
    owner(uid)
    if type(customer)!=int or customer<=0 or customer==uid or type(enabled)!=bool or not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise ValueError("Valid customer and reason required")
    with db:
        db.execute("BEGIN IMMEDIATE");ensure(db,sid)
        if enabled:db.execute("INSERT INTO story_user_blocks VALUES(?,?,?) ON CONFLICT(story_id,user_id) DO UPDATE SET reason=excluded.reason",(sid,customer,reason.strip()))
        else:db.execute("DELETE FROM story_user_blocks WHERE story_id=? AND user_id=?",(sid,customer))
        audit(db,uid,"customer_block",sid,{"user":customer,"blocked":enabled,"reason":reason.strip()})
def list_series(db,uid,search="",page=0,page_size=20):
    owner(uid)
    if not isinstance(search,str) or len(search)>120 or type(page)!=int or not 0<=page<=100000:raise ValueError("Invalid search")
    if type(page_size)!=int or not 1<=page_size<=20:raise ValueError("Invalid page size")
    from customer_experience import matches
    aliases={}
    if search:
        for sid,alias in db.execute("SELECT story_id,alias FROM story_title_aliases"):
            aliases.setdefault(sid,[]).append(alias)
    rows=[dict(r) for r in db.execute("SELECT id,title,licensed FROM stories ORDER BY title,id")
          if not search or matches(search,r["title"],*aliases.get(r["id"],[]))]
    return {"total":len(rows),"items":[dict(r,**row(db,r["id"])) for r in rows[page*page_size:(page+1)*page_size]]}
def detail(db,uid,sid):
    owner(uid)
    s=db.execute("SELECT id,title,licensed,author,studio,genre FROM stories WHERE id=?",(sid,)).fetchone()
    if not s:raise ValueError("Unknown series")
    from customer_experience import profile
    return dict(s,**row(db,sid),**profile(db,sid),aliases=[r[0] for r in db.execute("SELECT alias FROM story_title_aliases WHERE story_id=? ORDER BY alias",(sid,))],
                plans=[dict(r) for r in db.execute("SELECT plan,rupees,stars,enabled FROM series_packages WHERE story_id=? ORDER BY plan",(sid,))],
                blocks=[dict(r) for r in db.execute("SELECT user_id,reason FROM story_user_blocks WHERE story_id=? LIMIT 100",(sid,))])
def command(db,uid,text,call):
    # Native bot fallback; owner panel is the main mobile UI.
    words=text.split()
    if not words or words[0] not in ("/owner","/manage","/rename","/serieslink","/seriescontrol","/plancontrol","/customerblock","/salescontrol"):return False
    try:
        owner(uid)
        if words[0]=="/owner":
            from miniapp_mode import miniapp_url
            url=miniapp_url()
            if url:call("sendMessage",chat_id=uid,text="Owner control centre. Manage series, plans, access and payment settings.",protect_content=protect_for(uid),reply_markup={"inline_keyboard":[[{"text":"Open Owner Panel","web_app":{"url":url}}]]})
            else:call("sendMessage",chat_id=uid,text="Owner chat mode.\n/manage [search]\n/rename SID NAME\n/serieslink SID LINK|clear\n/seriescontrol SID archived|sales|playback on|off\n/plancontrol SID PLAN on|off\n/customerblock SID USER_ID on|off REASON\n/salescontrol on|off\n/setpackage SID PLAN INR STARS\n/payments\nMini App panel is disabled.",protect_content=protect_for(uid))
            return True
        if words[0]=="/manage":
            result=list_series(db,uid," ".join(words[1:]))
            out="\n".join(r["title"]+" | "+r["id"] for r in result["items"]) or "No series found"
        elif words[0]=="/rename" and len(words)>=3:update(db,uid,words[1],"title"," ".join(words[2:]));out="Series renamed"
        elif words[0]=="/serieslink" and len(words)==3:update(db,uid,words[1],"public_link","" if words[2]=="clear" else words[2]);out="Public link updated"
        elif words[0]=="/seriescontrol" and len(words)==4 and words[2] in ("archived","sales","playback") and words[3] in ("on","off"):update(db,uid,words[1],words[2],words[3]=="on");out="Series control saved"
        elif words[0]=="/plancontrol" and len(words)==4 and words[3] in ("on","off"):set_plan(db,uid,words[1],words[2],words[3]=="on");out="Plan control saved"
        elif words[0]=="/customerblock" and len(words)>=5 and words[3] in ("on","off"):block(db,uid,words[1],int(words[2]),words[3]=="on"," ".join(words[4:]));out="Customer access control saved"
        elif words[0]=="/salescontrol" and len(words)==2 and words[1] in ("on","off"):set_payments(db,uid,words[1]=="on");out="Payment switch saved. Server safety switch still applies."
        else:out="Open /owner for the control panel."
    except ValueError as e:out=str(e)
    call("sendMessage",chat_id=uid,text=out[:4000],protect_content=protect_for(uid));return True
