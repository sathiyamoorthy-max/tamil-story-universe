"""Owner-operated channel and authorized export intake. No external bot sessions."""
import os
import re
import time

import dealers
import intake_ops
import owner_controls
import telegram_vault

INTERFACES={"file-copy":"File Copy","save-pro":"SavePro"}
PROMPTS={"repair":"Story ID | audio/video | episode | replacement archive message ID in the same private vault. The bot must already have received this unprotected post.","reconcile":"Source chat ID | message ID | separately received archive message ID. Only a matching verified copy can be reconciled."}


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS reference_repairs(
      sid TEXT,kind TEXT,episode INTEGER,vault TEXT,mid INTEGER,owner INTEGER,state TEXT,created INTEGER,
      PRIMARY KEY(vault,mid));
    CREATE TABLE IF NOT EXISTS provider_uploads(
      chat TEXT, message INTEGER, source TEXT NOT NULL REFERENCES dealer_sources(chat),
      PRIMARY KEY(chat,message), FOREIGN KEY(chat,message) REFERENCES telegram_inbox(chat,message));
    CREATE TABLE IF NOT EXISTS provider_pauses(source TEXT PRIMARY KEY REFERENCES dealer_sources(chat));
    """)


def authorize(db,uid,source,sid):
    owner_controls.owner(uid)
    row=dealers.active(db,source)
    if (not row or row["interface"] not in INTERFACES or sid not in dealers.aliases(db,row) or
        not db.execute("SELECT 1 FROM dealer_titles WHERE dealer=? AND sid=?",(row["dealer"],sid)).fetchone()):
        raise ValueError("Current dealer, distribution rights and story mapping required")
    return row


def source_of(db,chat,message):
    row=db.execute("SELECT source FROM provider_uploads WHERE chat=? AND message=?",(chat,message)).fetchone()
    return row[0] if row else chat


def start(db,uid,source,sid,call):
    from owner_media_intake import series_target
    from native_menu import remember,btn,send
    from media_controls import verify_private
    row=authorize(db,uid,source,sid)
    title,target=series_target(db,sid)
    if db.execute("SELECT 1 FROM provider_pauses WHERE source=?",(source,)).fetchone():
        raise ValueError("Resume this source first")
    verify_private(target,call)
    authorize(db,uid,source,sid)
    remember(db,uid,"provider:"+source,sid)
    send(call,uid,f"{INTERFACES[row['interface']]} · {title}\n{source} → {target}\n"
         "Send only licensed, unprotected audio or video from this source. Caption ‘Episode 1’. "
         "The catalogue decides which source may supply each episode. Selection lasts 10 min.",
         [[btn("Queue","queue:0"),btn("Cancel selection","integrations")]])


def pause(db,uid,source,on):
    owner_controls.owner(uid)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=dealers.active(db,source)
        if not row or row["interface"] not in INTERFACES:raise ValueError("Source unavailable")
        if on:
            db.execute("INSERT OR IGNORE INTO provider_pauses VALUES(?)",(source,))
        else:
            db.execute("DELETE FROM provider_pauses WHERE source=?",(source,))
            db.execute("""UPDATE dealer_waiting SET due=0 WHERE chat=? OR EXISTS(
                SELECT 1 FROM provider_uploads p WHERE p.chat=dealer_waiting.chat AND
                p.message=dealer_waiting.message AND p.source=?)""",(source,source))
        owner_controls.audit(db,uid,"sync_pause" if on else "sync_resume",source,{})


def panel(db,uid,call,code):
    from native_menu import btn,send,prompt
    owner_controls.owner(uid)
    back=[[btn("Integrations","integrations"),btn("Owner","owner")]]
    if code=="integrations":
        common,_=telegram_vault.config()
        send(call,uid,"Integration Centre · authorized deliveries\n"
             "File Copy and SavePro use your approved channels or owner-supplied exports. No remote bot login.\n"
             f"Vault {'configured' if common else 'OFF'} · Intake {'ON' if intake_ops.globally_enabled(db) else 'paused'}\n"
             f"Signed catalogues {'ON' if os.getenv('DEALER_SYNC_ENABLED')=='true' else 'manual'}",
             [[btn(name,"providers:"+key+":0") for key,name in INTERFACES.items()],
              [btn("Dealers","dealers"),btn("Compare","office:compare")],
              [btn("Auto sync","sync"),btn("Import queue","queue:0")],
              [btn("Storage","storage"),btn("Owner","owner")]])
    elif code=="sync":
        recent=db.execute("""SELECT s.title,x.kind,x.first,x.last,x.gaps,x.held FROM dealer_scans x
          JOIN stories s ON s.id=x.sid WHERE x.checked IS NOT NULL ORDER BY x.checked DESC LIMIT 8""")
        lines=[f"{t[:24]} · {k} {a}–{b} · missing {n}, held {h}" for t,k,a,b,n,h in recent]
        send(call,uid,"Approved channel posts enter the durable queue automatically. "
             "The worker checks the selected source, format, edition and rights before copying. "
             "A listing cannot supply a file.\n"+intake_ops.report(db)+"\nRecent scan windows\n"+"\n".join(lines),
             [[btn("Full catalogue","office:snapshot"),btn("Compare","office:compare")],
              [btn("Pause / resume intake","intakeglobal"),btn("History","queue:0")]]+back)
    elif code in ("repair","reconcile"):prompt(db,uid,call,code)
    elif m:=re.fullmatch(r"providers:(file-copy|save-pro):([0-9]{1,5})",code):
        label,page=m[1],int(m[2])
        rows=db.execute("""SELECT s.chat,d.name,s.state,s.checkpoint FROM dealer_sources s JOIN dealers d ON d.id=s.dealer
            WHERE s.interface=? ORDER BY s.chat LIMIT 7 OFFSET ?""",(label,page*6)).fetchall()
        buttons=[[btn(f"{name[:22]} · {state} · #{seq}","source:"+chat+":0")] for chat,name,state,seq in rows[:6]]
        nav=[]
        if page:nav.append(btn("◀",f"providers:{label}:{page-1}"))
        if len(rows)>6:nav.append(btn("▶",f"providers:{label}:{page+1}"))
        if nav:buttons.append(nav)
        send(call,uid,INTERFACES[label]+f" · interface {label}\nSelect a registered source. "
             "New source? Map the authorized channel in Stories first.",
             [[btn("இணைத்த சேனலில் தொடங்கு","channels:0:"+label),btn("＋ இணைக்க","connect")]]+
             buttons+[[btn("Stories","series:0"),btn("Register","office:register")]]+back)
    elif m:=re.fullmatch(r"(source|pause|resume|verify):(-100[0-9]{1,16}):([0-9]{1,5})",code):
        op,chat,page=m[1],m[2],int(m[3])
        src=db.execute("SELECT * FROM dealer_sources WHERE chat=?",(chat,)).fetchone()
        if not src or src["interface"] not in INTERFACES:raise ValueError("Unknown provider")
        status="not checked"
        if op=="verify":
            info=call("getChat",chat_id=chat)
            me=call("getMe")
            member=call("getChatMember",chat_id=chat,user_id=me["id"])
            if (str(info.get("id"))!=chat or info.get("type")!="channel" or info.get("has_protected_content")
                    or member.get("status")!="administrator"):
                raise ValueError("Channel permission unavailable or protected")
            status="bot admin verified"
        if op in ("pause","resume"):pause(db,uid,chat,op=="pause")
        paused=bool(db.execute("SELECT 1 FROM provider_pauses WHERE source=?",(chat,)).fetchone())
        try:dealers.active(db,chat)
        except ValueError:status="rights inactive"
        mapped=db.execute("""SELECT t.rowid,s.title,t.sid FROM dealer_titles t JOIN stories s ON s.id=t.sid
           WHERE t.dealer=? ORDER BY t.rowid""",(src["dealer"],)).fetchall()
        allowed=dealers.aliases(db,src)
        rows=[x for x in mapped if x["sid"] in allowed][page*5:page*5+6]
        buttons=[[btn("Import · "+r[1][:32],f"ingest:{chat}:{r[0]}")] for r in rows[:5]]
        nav=[]
        if page:nav.append(btn("◀",f"source:{chat}:{page-1}"))
        if len(rows)>5:nav.append(btn("▶",f"source:{chat}:{page+1}"))
        if nav:buttons.append(nav)
        sync=time.strftime("%d %b %H:%M UTC",time.gmtime(src["synced"])) if src["synced"] else "none"
        send(call,uid,f"{INTERFACES[src['interface']]} · {chat}\n{src['state']} · {status}\n"
             f"Catalogue #{src['checkpoint']} · {sync}\nSource intake {'paused' if paused else 'on'}\n"
             "Select a title for authorized owner upload. Destination is set in Stories → Storage.",
             buttons+[[btn("Verify channel",f"verify:{chat}:0"),btn("Resume" if paused else "Pause",
                         ("resume:" if paused else "pause:")+chat+":0")],
                      [btn("Map title","office:map"),btn("Storage","series:0")]]+back)
    elif m:=re.fullmatch(r"ingest:(-100[0-9]{1,16}):([0-9]{1,19})",code):
        item=db.execute("SELECT sid FROM dealer_titles WHERE rowid=?",(int(m[2]),)).fetchone()
        if not item:raise ValueError("Mapping not found")
        start(db,uid,m[1],item[0],call)
    elif m:=re.fullmatch("queue:([0-9]{1,6})",code):
        page=int(m[1])
        rows=db.execute("""SELECT i.chat,i.message,i.state,coalesce(p.source,i.chat),coalesce(b.attempt,0)
                FROM telegram_inbox i LEFT JOIN provider_uploads p USING(chat,message)
                LEFT JOIN intake_backoff b USING(chat,message) ORDER BY i.rowid DESC LIMIT 11 OFFSET ?""",(page*10,)).fetchall()
        lines=[f"{chat} | {msg} · {state} · {source} · retries {n}" for chat,msg,state,source,n in rows[:10]]
        nav=[]
        if page:nav.append(btn("◀",f"queue:{page-1}"))
        if len(rows)>10:nav.append(btn("▶",f"queue:{page+1}"))
        send(call,uid,"Import history · chat | message · state · source\n"+("\n".join(lines) or "No imports"),
             ([nav] if nav else [])+[[btn("Retry safe failure","intakeretry"),btn("Cancel task","intakecancel")],
               [btn("Reconcile copy","reconcile"),btn("Refresh",code)]]+back)
    else:return False
    return True


def submit(db,uid,call,action,sid,text):
    from native_menu import btn,send,clear
    owner_controls.owner(uid)
    if action.startswith("provider:"):
        raise ValueError("Send an authorized audio or video, or cancel.")
    if action=="repair":
        from native_office import fields
        story,kind,number,mid=fields(text,4)
        with db:
            db.execute("BEGIN IMMEDIATE")
            asset,archive=repair_inputs(db,uid,story,kind,int(number),int(mid))
            db.execute("INSERT INTO reference_repairs VALUES(?,?,?,?,?,?,?,?)",
                       (story,kind,int(number),asset["vault_chat"],int(mid),uid,"queued",int(time.time())))
            owner_controls.audit(db,uid,"reference_queued",story,{"episode":int(number)})
        clear(db,uid)
        send(call,uid,"Queued for hash verification. No entitlement changes.",[[btn("Tasks","tasks")]])
        return True
    if action!="reconcile":return False
    from native_office import fields
    chat,mid,archive=fields(text,3)
    telegram_vault.reconcile_copy(db,uid,chat,int(mid),int(archive))
    clear(db,uid)
    send(call,uid,"Archive content verified and reconciled.",[[btn("Queue","queue:0")]])
    return True


def repair_inputs(db,actor,sid,kind,n,mid):
    owner_controls.owner(actor)
    if kind not in ("audio","video") or not 1<=n<=1000000 or mid<=0:
        raise ValueError("Invalid reference")
    sql="SELECT a.*,e.digest AS content_hash FROM telegram_audio a JOIN episodes e USING(story_id,number)" if kind=="audio" else "SELECT *,digest AS content_hash FROM video_assets"
    asset=db.execute(sql+" WHERE story_id=? AND number=?",(sid,n)).fetchone()
    if not asset or mid==asset["vault_message"]:raise ValueError("Need an independent archive post")
    chat=asset["vault_chat"]
    row=db.execute("""SELECT i.*,k.kind FROM telegram_inbox i JOIN vault_media_kind k USING(chat,message)
        WHERE i.chat=? AND i.message=? AND protected=0 AND state IN ('review','duplicate','queued')""",(chat,mid)).fetchone()
    if not row or row["kind"]!=kind or telegram_vault.resolve_import(db,row)[:3]!=(sid,n,chat):
        raise ValueError("Repost the same licensed episode in its mapped private vault")
    receipt=db.execute("SELECT chat,digest FROM dealer_receipts WHERE sid=? AND kind=? AND number=?",(sid,kind,n)).fetchone()
    if receipt:
        src=dealers.active(db,receipt["chat"])
        if not src or sid not in dealers.aliases(db,src) or asset["content_hash"]!=receipt["digest"]:
            raise ValueError("Recheck dealer permission")
    return asset,row


def repair_next(db,call=None,download=None):
    from media_controls import verify_private
    from gateway import digest
    if not intake_ops.globally_enabled(db):return
    item=db.execute("SELECT * FROM reference_repairs WHERE state='queued' ORDER BY created LIMIT 1").fetchone()
    if not item:return
    args=tuple(item[k] for k in ("owner","sid","kind","episode","mid"))
    actor,sid,kind,n,mid=args
    key=(item["vault"],mid)
    try:
        asset,row=repair_inputs(db,*args)
        if asset["vault_chat"]!=key[0]:raise ValueError()
        verify_private(key[0],call or telegram_vault.api)
        data=(download or telegram_vault.fetch_audio)(row["file_id"])
        if digest(data)!=asset["content_hash"]:raise ValueError()
        with db:
            db.execute("BEGIN IMMEDIATE")
            current,archive=repair_inputs(db,*args)
            if tuple(asset)!=tuple(current) or tuple(row)!=tuple(archive):raise ValueError()
            if not db.execute("UPDATE reference_repairs SET state='verified' WHERE vault=? AND mid=? AND state='queued'",key).rowcount:return
            table="telegram_audio" if kind=="audio" else "video_assets"
            db.execute(f"UPDATE {table} SET file_id=?,file_unique=?,vault_message=? WHERE story_id=? AND number=?",
                       (row["file_id"],row["file_unique"],mid,sid,n))
            db.execute("UPDATE telegram_inbox SET state='stored',reason='' WHERE chat=? AND message=?",key)
            owner_controls.audit(db,actor,"reference_repaired",sid,{"episode":n})
    except Exception:
        with db:
            if db.execute("UPDATE reference_repairs SET state='held' WHERE vault=? AND mid=? AND state='queued'",key).rowcount:
                owner_controls.audit(db,actor,"reference_held",sid,{"episode":n})
