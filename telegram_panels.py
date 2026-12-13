"""Native panels over the existing catalogue, support and business ledgers."""
from datetime import datetime
import os
from pathlib import Path
import re
import time
from zoneinfo import ZoneInfo

import media_passes
import owner_controls as controls
import rewards
import store

PROMPTS = {
    "promo":"Enter the gift code in this private chat.",
    "request":"எந்தக் கதை வேண்டும்? Enter the series name.",
    "profile":"ongoing / completed / unknown | category | short description",
    "alias":"Enter an alternative spelling of this story title.",
    "expense":"Unique expense reference | category or dealer | amount in paise",
    "giftcode":"Story ID | days (1–365) · creates a single-use gift valid for seven days.",
    "trialoffer":"Story ID | trial days (0–7). 0 disables the trial.",
    "credit":"Invited user ID | verified Stars order ID | noncash points",
    "newcampaign":"Story ID | platform | UTC date and time YYYY-MM-DD HH:MM | public promotion rights | CONFIRM",
    "newscript":"Original title | episode | rights reference | series bible (at least 30 characters)",
    "bonus":"first / renewal | loyalty points (0 disables, up to 10000). Future independently verified Stars orders only.",
    "term":"New monthly orders only. Choose 28, 29, 30 or 31 days. Existing orders and grants keep their terms.",
    "policy":"daily / referrals / promotions / marketing | on / off",
}
FILTERS={"audio":"Audio","video":"Video","advance":"Advance","latest":"புதியவை",
         "completed":"Completed","ongoing":"Ongoing"}


def enabled(db,name):
    row=db.execute("SELECT value FROM owner_settings WHERE key=?",("feature:"+name,)).fetchone()
    return not row or row[0]=="on"


def filtered(db,uid,name,page,call):
    from native_menu import btn,send
    if name not in FILTERS:raise ValueError("Unknown filter")
    # Keep playback, individual blocks and hidden episodes out of discovery.
    rows=db.execute("""WITH available AS (
      SELECT story_id, number, 'audio' kind FROM visible_audio
      UNION ALL SELECT story_id, number, 'video' FROM visible_video)
      SELECT s.id,s.title,MAX(coalesce(e.created,0)) AS added
      FROM available a JOIN stories s ON s.id=a.story_id
      LEFT JOIN story_controls c ON c.story_id=s.id LEFT JOIN story_profiles p ON p.story_id=s.id
      LEFT JOIN episode_events e ON e.story_id=s.id AND e.number=a.number
      LEFT JOIN advance_windows w ON w.sid=s.id AND w.kind=a.kind AND w.number=a.number
      WHERE s.licensed=1 AND coalesce(c.archived,0)=0 AND coalesce(c.playback,1)=1
      AND NOT EXISTS(SELECT 1 FROM story_user_blocks b WHERE b.story_id=s.id AND b.user_id=?)
      AND (a.kind=? OR p.status=? OR (?='advance' AND w.opens>?) OR (?='latest' AND e.created IS NOT NULL))
      GROUP BY s.id ORDER BY added DESC,s.title,s.id LIMIT 7 OFFSET ?""",
      (uid,name,name,name,int(time.time()),name,page*6)).fetchall()
    buttons=[[("📖 "+r[1][:42],"story:"+r[0])] for r in rows[:6]]
    nav=[]
    if page:nav.append(btn("◀",f"filter:{name}:{page-1}"))
    if len(rows)>6:nav.append(btn("▶",f"filter:{name}:{page+1}"))
    if nav:buttons.append(nav)
    send(call,uid,FILTERS[name]+("" if rows else " · தற்போது கதைகள் இல்லை"),
         buttons+[[btn("வகைகள்","browse"),btn("முகப்பு","home")]])


def customer(db,uid,call,code):
    from native_menu import send,btn,prompt
    back=[[btn("கணக்கு","account"),btn("முகப்பு","home")]]
    match=re.fullmatch(r"filter:([a-z]+):([0-9]{1,6})",code)
    if match:
        filtered(db,uid,match[1],int(match[2]),call)
    elif code=="browse":
        send(call,uid,"கதை வகைகள்",[[btn(FILTERS[k],"filter:"+k+":0") for k in pair]
             for pair in (("audio","video"),("completed","ongoing"),("latest","advance"))]
             +[[btn("எல்லாக் கதைகளும்","stories"),btn("முகப்பு","home")]])
    elif code=="profile":
        sent=db.execute("SELECT count(*) FROM native_requests WHERE user_id=? AND state='sent'",(uid,)).fetchone()[0]
        active=len(store.access_expiries(db,uid))
        send(call,uid,f"என் விவரம் · Telegram ID {uid}\nஅனுமதியுள்ள கதைகள் {active}\nசமீபத்தில் பெற்ற பகுதிகள் {sent}\nபுள்ளிகள் {rewards.balance(db,uid)}",back)
    elif code=="help":
        rows=[[btn("Request series","request"),btn("Support","support")]]
        channel=os.getenv("PUBLIC_CHANNEL","").removeprefix("@")
        if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{4,31}",channel):
            call("sendMessage",chat_id=uid,text="Official channel",protect_content=True,
                 reply_markup={"inline_keyboard":[[{"text":"Telegram","url":"https://t.me/"+channel}]]})
        send(call,uid,"கதையைத் தேர்வு செய்து Audio அல்லது Video பகுதியில் எண் தேர்ந்தெடுக்கவும். "
             "சந்தா முடிந்தால் புதிய பகுதிகளைப் பெற முடியாது. உதவிக்கு Support அழுத்தவும்.",
             rows+[[btn("How to browse","browse"),btn("முகப்பு","home")]])
    elif code=="rewards":
        points=dict(db.execute("SELECT key,value FROM owner_settings WHERE key LIKE 'bonus:%'"))
        send(call,uid,f"Rewards · {rewards.balance(db,uid)} points\nFirst purchase +{points.get('bonus:first',0)} · Renewal +{points.get('bonus:renewal',0)}\nபுள்ளிகளைப் பணமாக மாற்ற முடியாது.",
             [[btn("Daily bonus","daily"),btn("Refer & Earn","refer")],[btn("Promo code","promo")]]+back)
    elif code=="daily":
        if not enabled(db,"daily"):raise ValueError("Daily bonus paused")
        day=datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
        balance=store.claim_daily(db,uid,day)
        send(call,uid,f"{day} · தினமும் ஒருமுறை மட்டும். Points {balance}",back)
    elif code=="refer":
        if not enabled(db,"referrals"):raise ValueError("Referral programme paused")
        send(call,uid,"தகுதியான முதல் வாங்குதலைச் சரிபார்த்த பிறகே புள்ளிகள்.\n"
             f"https://t.me/TamilStoryUniversebot?start=ref_{uid}",back)
    elif code in ("promo","request"):prompt(db,uid,call,code)
    elif re.fullmatch("trial:[A-Za-z0-9_-]{1,40}",code):
        if not enabled(db,"promotions"):raise ValueError("Trials paused")
        days=rewards.claim_trial(db,uid,code[6:])["days"]
        send(call,uid,f"Trial active · {days} days",[[btn("My Library","library")]]+back)
    elif code=="notices" or code in ("news:on","news:off"):
        if code.startswith("news:"):
            with db:
                db.execute("""INSERT INTO notification_preferences VALUES(?,?,?)
                    ON CONFLICT(user_id) DO UPDATE SET enabled=excluded.enabled,since=excluded.since""",
                    (uid,int(code=="news:on"),int(time.time())))
        current=db.execute("SELECT enabled FROM notification_preferences WHERE user_id=?",(uid,)).fetchone()
        send(call,uid,"Episode alerts · "+("ON" if current and current[0] else "OFF")+
             "\nDelivery requires server alerts and active access.",[[btn("ON","news:on"),btn("OFF","news:off")]]+back)
    else:return False
    return True


def business_report(db,uid):
    controls.owner(uid)
    import payment_review
    now=int(time.time())
    active=db.execute("SELECT COUNT(DISTINCT user_id) FROM grants WHERE revoked=0 AND (expires IS NULL OR expires>?)",(now,)).fetchone()[0]
    expired=db.execute("SELECT COUNT(*) FROM grants WHERE revoked=0 AND expires<=?",(now,)).fetchone()[0]
    pending=db.execute("SELECT COUNT(*) FROM payment_review WHERE state='pending'").fetchone()[0]
    lines=[f"Active grant holders {active} · Expired grants {expired}",f"Pending receipts {pending}","Payments · rolling windows"]
    for r in payment_review.reviewed_sales(db,now):
        lines.append(f"{r['days']}d · {r['orders']} orders · {r['stars_after_refunds']} net Stars · {r['stars_refunded']} refunded")
    start=now-30*86400
    cash=db.execute("SELECT coalesce(sum(amount),0) FROM web_orders WHERE state='active' AND activated BETWEEN ? AND ?",(start,now)).fetchone()[0]
    spent=db.execute("SELECT coalesce(sum(paise),0) FROM expenses WHERE created BETWEEN ? AND ?",(start,now)).fetchone()[0]
    lines.append(f"30d active web payments ₹{cash/100:.2f} · expenses ₹{spent/100:.2f}")
    lines.append("₹1,00,000 target · Stars excluded from INR totals")
    eligible,renewed=db.execute("""WITH expiring AS (SELECT DISTINCT user_id,scope,approved_at,approved_at+duration_days*86400 AS due
        FROM renewal_ledger JOIN grants USING(charge,user_id) WHERE revoked=0 AND approved_at+duration_days*86400 BETWEEN ? AND ?)
        SELECT count(*),coalesce(sum(EXISTS(SELECT 1 FROM renewal_ledger b JOIN grants g ON g.charge=b.charge
        WHERE b.user_id=a.user_id AND b.scope=a.scope AND b.approved_at>a.approved_at
          AND b.approved_at<=a.due AND g.revoked=0)),0) FROM expiring a""",(start,now)).fetchone()
    lines.append("30d repeat grants by nominal expiry · "+(f"{renewed}/{eligible} ({100*renewed/eligible:.1f}%)" if eligible else "no cohort"))
    popular=db.execute("""SELECT title,count(*) FROM native_requests n JOIN stories s ON s.id=n.story_id
        WHERE state='sent' AND created>=? GROUP BY s.id ORDER BY count(*) DESC LIMIT 5""",(now-86400,)).fetchall()
    return "\n".join(lines+["Top confirmed sends · 24h"]+[f"{n} · {t[:50]}" for t,n in popular])


def owner_panel(db,uid,call,code):
    from native_menu import btn,send,prompt
    controls.owner(uid)
    back=[[btn("Owner","owner")]]
    if code in PROMPTS and code not in ("profile","alias","promo","request"):
        prompt(db,uid,call,code)
    elif code=="settings":
        from business_controls import duration
        send(call,uid,"Settings",[[btn(f"Monthly · {duration(db,'monthly')} days","term")],[btn("Health","health"),btn("Software updates","updates")],
            [btn("Staff","staff"),btn("Sales","sales")],[btn("Packages","global"),btn("Feature switches","policy")],
            [btn("New series","new"),btn("Search","osearch")]]+back)
    elif code=="health":
        import operations
        root=Path(os.getenv("STORY_DB","data/store.db")).resolve().parent
        if not root.exists():raise ValueError("Database directory unavailable")
        data=operations.report(db,root)
        send(call,uid,f"Disk free {data['disk_free_mb']} MiB\nMedia {data['media_alert']}\nBackup age (hours) {data['backup_age_hours']}\nUnresolved copies {data['old_copies']}",back)
    elif code=="updates":
        import upstream_watch
        r=upstream_watch.report(db,uid)
        lines=[f"Adapter {r['adapter']} · Reference monitor "+("ON" if r["enabled"] else "OFF")]
        for head in r["heads"]:
            lines.append(f"{head['repo']} · {head['status']}\nTracking {head['accepted'][:8]} · observed {head['observed'][:8]}"
                         +(" · prior "+head["previous"][:8] if head["previous"] else ""))
        for item in r["checks"][:4]:
            lines.append(f"{item['repo']} {item['sha'][:8]} · local export test {item['outcome']}")
        lines.append("Only reviewed releases can be deployed through GitHub.")
        send(call,uid,"\n".join(lines),back)
    elif code=="tasks":
        rows=db.execute("SELECT action,created FROM owner_audit ORDER BY id DESC LIMIT 10")
        send(call,uid,"Owner activity\n"+"\n".join(time.strftime("%d %b %H:%M UTC",time.gmtime(t))+" · "+a for a,t in rows),
             [[btn("Import queue","queue:0"),btn("Storage","storage")]]+back)
    elif code.startswith("customers:") and re.fullmatch(r"customers:[0-9]{1,19}",code):
        cursor=int(code.split(":")[1]) or 2**63-1
        rows=media_passes.directory(db,uid,cursor)
        lines=[f"{x['user_id']} · {x['current_passes']}/{x['grants_count']} active" for x in rows[:12]]
        nav=[[btn("Next","customers:"+str(rows[11]["user_id"]))]] if len(rows)>12 else []
        send(call,uid,"Customers · current / total grants\n"+("\n".join(lines) or "No grants"),
             nav+[[btn("Gifts / revoke","passes"),btn("Tickets","inbox")]]+back)
    elif code=="promotions":
        send(call,uid,"Loyalty · gifts, trials and verified referral credits",
            [[btn("Gift code","giftcode"),btn("Trial offer","trialoffer")],
             [btn("Referral credit","credit"),btn("Feature switches","policy")],[btn("Purchase & renewal bonus","bonus")]]+back)
    elif code=="marketing":
        import campaigns
        queue=dict(db.execute("SELECT state,count(*) FROM campaigns GROUP BY state"))
        platforms=[p for p in campaigns.PLATFORMS if campaigns.ready(p,os.environ)]
        send(call,uid,"Marketing · "+("ON" if enabled(db,"marketing") and os.getenv("CAMPAIGNS_ENABLED")=="true" else "OFF")+
             "\nConfigured channels · "+(", ".join(platforms) or "none")+"\n"+str(queue),
             [[btn("Schedule","newcampaign"),btn("Feature switches","policy")]]+back)
    elif code=="studio":
        import studio
        jobs=studio.job_list()
        send(call,uid,"Original Story Studio · "+("worker enabled" if os.getenv("STUDIO_ENABLED")=="true" else "worker OFF")+
             "\n"+"\n".join(f"{j['title'][:45]} · {j['episode']} · {j['status']}" for j in jobs[:8]),
             ([[btn("Queue original","newscript")]] if os.getenv("STUDIO_ENABLED")=="true" else [])+back)
    else:return False
    return True


def submit(db,uid,call,action,sid,text):
    if action not in PROMPTS:return False
    from native_menu import clear,btn,send
    import native_office
    message="Saved"
    if action=="request":
        import release_services
        release_services.ticket(db,uid,"other","Series request · "+text)
        message="கதை கோரிக்கை பதிவானது."
    elif action=="promo":
        if os.getenv("PROMOS_ENABLED")!="true" or not enabled(db,"promotions"):
            raise ValueError("Promotions disabled")
        rewards.claim_promo(db,uid,text)
        message="Code applied"
    else:
        controls.owner(uid)
        fields=lambda n:native_office.fields(text,n)
        if action in ("profile","alias"):
            from telegram_vault import norm
            with db:
                db.execute("BEGIN IMMEDIATE")
                controls.ensure(db,sid)
                if action=="profile":
                    status,category,description=fields(3)
                    if status not in ("unknown","ongoing","completed") or len(category)>40 or len(description)>500:
                        raise ValueError("Check status, category and description")
                    db.execute("INSERT OR REPLACE INTO story_profiles VALUES(?,?,?)",(sid,status,description))
                    db.execute("UPDATE stories SET genre=? WHERE id=?",(category,sid))
                else:
                    if len(text)>120 or any(k!=sid and norm(a)==norm(text) for k,a in db.execute(
                        "SELECT id,title FROM stories UNION SELECT story_id,alias FROM story_title_aliases")):
                        raise ValueError("Conflicting or long alias")
                    db.execute("INSERT OR IGNORE INTO story_title_aliases VALUES(?,?)",(sid,text))
                controls.audit(db,uid,action,sid,{})
        elif action=="bonus":
            name,points=fields(2)
            if name not in ("first","renewal") or not 0<=int(points)<=10000:raise ValueError("Invalid bonus")
            with db:
                db.execute("INSERT OR REPLACE INTO owner_settings VALUES(?,?)",("bonus:"+name,str(int(points))))
                controls.audit(db,uid,"bonus",name,int(points))
        elif action=="term":
            from business_controls import set_monthly
            set_monthly(db,uid,int(text))
        elif action=="policy":
            name,flag=fields(2)
            if name not in ("daily","referrals","promotions","marketing") or flag not in ("on","off"):
                raise ValueError("Invalid feature switch")
            with db:
                db.execute("INSERT OR REPLACE INTO owner_settings VALUES(?,?)",("feature:"+name,flag))
                controls.audit(db,uid,"feature",name,flag)
        elif action=="expense":
            ref,category,paise=fields(3)
            media_passes.expense(db,uid,dict(reference=ref,category=category,paise=int(paise)))
        elif action in ("giftcode","trialoffer"):
            story,days=fields(2)
            result=rewards.manage_promotion(db,uid,dict(story=story,days=int(days),operation="gift" if action=="giftcode" else "trial"))
            if "code" in result:message="Single-use code · "+result["code"]
        elif action=="credit":
            import referral_credit
            invited,order,points=fields(3)
            receipt=db.execute("SELECT charge FROM payment_review WHERE user_id=? AND order_id=? AND state='active'",(int(invited),order)).fetchone()
            if not receipt or not enabled(db,"referrals"):raise ValueError("Active verified purchase required")
            referral_credit.credit(db,int(invited),receipt[0],int(points))
        elif action=="newcampaign":
            import campaigns
            story,platform,stamp,rights,confirmation=fields(5)
            if confirmation!="CONFIRM" or platform not in ("telegram","main","x","wordpress","facebook"):
                raise ValueError("Use an approved text platform and confirm rights")
            due=int(datetime.strptime(stamp,"%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("UTC")).timestamp())
            if due<time.time() or not campaigns.ready(platform,os.environ):raise ValueError("Select a configured platform and future time")
            campaigns.schedule(db,uid,story,platform,due,rights)
        elif action=="newscript":
            import studio
            if os.getenv("STUDIO_ENABLED")!="true":raise ValueError("Studio worker disabled")
            title,episode,rights,bible=fields(4)
            try:studio.queue(title,bible,int(episode),rights_reference=rights)
            except OSError:raise ValueError("Check existing jobs and Studio storage") from None
            message="Queued for separate Studio worker"
    clear(db,uid)
    send(call,uid,message,[[btn("Home","home")]])
    return True
