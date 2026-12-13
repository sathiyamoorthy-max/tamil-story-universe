"""Telegram long-polling storefront. Stars prices explicitly configured by operator."""
import gateway
import os,json,time,uuid,urllib.request
from pathlib import Path
from store import connect,init,settle,refund,allowed
from combos import create_order,checkout_ready
from subscriber_channel import invite,join
import recurring
import chat_library
import native_menu
import native_delivery
import bot_heartbeat
import payment_review as review
import payment_cards
import owner_controls as controls
import business_controls as business
from telegram_vault import enqueue as vault_enqueue
TOKEN=os.environ["TELEGRAM_BOT_TOKEN"]
from miniapp_mode import miniapp_url,bot_only
URL=miniapp_url()
DB=os.getenv("STORY_DB","data/store.db")
LIVE=not bot_only() and os.getenv("LIVE_PAYMENTS_ENABLED","false").lower()=="true"
RECURRING=False # New automatic renewals disabled while two-person review is required.
CALENDAR=False # Rolling passes, never calendar-month cutoff.
MONTH_DAYS=30
MONTH_LABEL="30 days"
PLAN_DAYS=business.PLANS
def plan_label(days):return "Lifetime" if days==0 else str(days)+" days"
PRICES=json.loads(os.getenv("STAR_PRICES_JSON","{}"))
ALL_PRICES=json.loads(os.getenv("ALL_PLAN_STARS_JSON","{}"))
COMBOS=json.loads(os.getenv("COMBO_OFFERS_JSON","{}"))
from chat_protection import outgoing,protect_for

def call(method,**data):
    if bot_only() and method in ("sendInvoice","createInvoiceLink","refundStarPayment"):
        raise ValueError("Native checkout disabled")
    data=outgoing(method,data)
    req=urllib.request.Request(gateway.base()+"/bot"+TOKEN+"/"+method,data=json.dumps(data).encode(),headers={"Content-Type":"application/json"})
    with gateway.request(req,timeout=40) as r: result=json.load(r)
    if not result["ok"]: raise RuntimeError(method)
    return result["result"]
def offer_callback(c,q):
    import re
    data=q.get("data","")
    if not isinstance(data,str) or not data.startswith("offer:"):return False
    uid=q.get("from",{}).get("id");chat=q.get("message",{}).get("chat",{})
    m=re.fullmatch(r"offer:([A-Za-z0-9_-]{1,40}):(weekly|monthly|yearly|lifetime):([0-9]{1,6})",data)
    if not m or chat.get("type")!="private" or chat.get("id")!=uid or not controls.payments_open(c,LIVE and bool(miniapp_url())):
        call("answerCallbackQuery",callback_query_id=q["id"],text="Offer unavailable");return True
    try:order,stars,days=review.create(c,uid,m[1],m[2],expected_stars=int(m[3]))
    except ValueError as e:
        call("answerCallbackQuery",callback_query_id=q["id"],text=str(e)[:180],show_alert=True);return True
    call("answerCallbackQuery",callback_query_id=q["id"])
    call("sendInvoice",chat_id=uid,title="Story Universe package",description=plan_label(days)+"; access after two-person review",payload=order,currency="XTR",provider_token="",prices=[{"label":"Story access","amount":stars}],start_parameter="package")
    return True
def handle(u,c):
    if "callback_query" in u:
        if native_delivery.callback(c,u["callback_query"],call):return
        if native_menu.callback(c,u["callback_query"],call):return
        if offer_callback(c,u["callback_query"]):return
        if not payment_cards.callback(c,u["callback_query"],call):chat_library.callback(c,u["callback_query"],call)
        return
    if "channel_post" in u:
        vault_enqueue(c,u["channel_post"]);return
    if "chat_join_request" in u:
        join(c,u["chat_join_request"],call);return
    if "pre_checkout_query" in u:
        q=u["pre_checkout_query"]
        if str(q.get("invoice_payload","")).startswith("sub_"):
            ok=recurring.precheckout(c,q,RECURRING)
            call("answerPreCheckoutQuery",pre_checkout_query_id=q["id"],ok=ok,**({} if ok else {"error_message":"Subscription checkout unavailable"}));return
        row=c.execute("SELECT o.* FROM orders o WHERE o.id=? AND o.user_id=? AND o.stars=? AND o.paid=0 AND (o.story_id LIKE 'combo:%' OR EXISTS(SELECT 1 FROM stories s WHERE s.licensed=1 AND (o.story_id=s.id OR o.story_id='*') AND (EXISTS(SELECT 1 FROM visible_audio e WHERE e.story_id=s.id) OR EXISTS(SELECT 1 FROM visible_video v WHERE v.story_id=s.id))))",(q["invoice_payload"],q["from"]["id"],q["total_amount"])).fetchone()
        ok=bool(controls.payments_open(c,LIVE and bool(miniapp_url())) and review.configured(c) and row and q["currency"]=="XTR")
        if ok and row["story_id"].startswith("combo:"): ok=checkout_ready(c,row["id"])
        if ok:ok=review.claim_checkout(c,row["id"],q["id"])
        call("answerPreCheckoutQuery",pre_checkout_query_id=q["id"],ok=ok,**({} if ok else {"error_message":"Order unavailable"}))
        return
    m=u.get("message",{})
    if m.get("chat",{}).get("type")!="private": return
    uid=m["from"]["id"]; chat=m["chat"]["id"]
    if type(uid)!=int or uid<=0 or uid!=chat:return
    if "refunded_payment" in m:
        p=m["refunded_payment"]
        if p["currency"]=="XTR":
            refund(c,p["telegram_payment_charge_id"],uid)
        return
    if "successful_payment" in m:
        p=m["successful_payment"]
        if str(p.get("invoice_payload","")).startswith("sub_") or p.get("is_recurring"):
            ok=recurring.receipt(c,uid,p,m["date"])
            call("sendMessage",chat_id=chat,text="Subscription payment confirmed. Use /cancel_subscription to stop future renewal." if ok else "Subscription payment needs reconciliation. Contact @toonworldvsm2.");return
        if review.record(c,uid,p):
            call("sendMessage",chat_id=chat,text="Payment received. Access is pending independent admin and owner verification.")
            payment_cards.notify(c,p["invoice_payload"],call)
        else: call("sendMessage",chat_id=chat,text="Payment needs support review. Contact @toonworldvsm2.")
        return
    from owner_media_intake import handle as handle_owner_media
    if handle_owner_media(c,uid,m,call):return
    if not isinstance(m.get("text"),str) or not m["text"].strip():
        call("sendMessage",chat_id=chat,text="Use /menu to choose an action. Private media uploads are not enabled here.",protect_content=protect_for(chat));return
    text=m["text"].split()
    if text and text[0]=="/start" and len(text)==2 and text[1].startswith("ref_"):
        raw=text[1][4:]
        if native_menu.telegram_panels.enabled(c,"referrals") and raw.isdecimal() and len(raw)<=16 and 0<int(raw)<2**52 and int(raw)!=uid and not c.execute("SELECT 1 FROM orders WHERE user_id=?",(uid,)).fetchone():
            with c: c.execute("INSERT OR IGNORE INTO referrals VALUES(?,?)",(uid,int(raw)))
    if text and text[0]=="/whoami":
        role=review.role(uid,c) or "customer"
        call("sendMessage",chat_id=chat,text=f"Telegram ID: {uid}\nRole: {role}",protect_content=protect_for(chat));return
    if native_menu.message(c,uid,chat,m.get("text",""),call):return
    if controls.command(c,uid,m.get("text",""),call):return
    if text and text[0]=="/myorders":
        payment_cards.orders(c,uid,call);return
    if text and text[0]=="/myplan":
        payment_cards.plan(c,uid,call);return
    if text and text[0]=="/setpackage" and len(text)==5:
        try:
            result=review.set_package(c,uid,text[1],text[2],int(text[3]),int(text[4]))
            answer="Package saved." if result=="published" else "Price proposed for owner review."
        except ValueError as e:answer=str(e)
        call("sendMessage",chat_id=chat,text=answer);return
    if text and text[0]=="/payments":
        try:answer="\n".join(x["order_id"]+" | "+str(x["stars"])+" Stars | "+x["story_id"] for x in review.pending(c,uid))[:4000] or "No pending receipts."
        except ValueError:answer="Staff only."
        call("sendMessage",chat_id=chat,text=answer,protect_content=protect_for(chat));return
    if text and text[0]=="/approve" and len(text)==2:
        try:
            state,customer=review.approve(c,uid,text[1]);answer="Payment "+state
            if state=="pending":payment_cards.notify(c,text[1],call)
            if state=="active":
                try:call("sendMessage",chat_id=customer,text="Both reviewers approved. Open My Library.")
                except Exception:pass
        except ValueError as e:answer=str(e)
        call("sendMessage",chat_id=chat,text=answer);return
    if text and text[0]=="/package" and len(text)==3:
        if not controls.payments_open(c,LIVE and bool(miniapp_url())):call("sendMessage",chat_id=chat,text="Payments disabled.");return
        try:order,stars,days=review.create(c,uid,text[1],text[2],CALENDAR)
        except ValueError as e:call("sendMessage",chat_id=chat,text=str(e));return
        call("sendInvoice",chat_id=chat,title="Story Universe package",description=plan_label(days)+"; access after two-person review",payload=order,currency="XTR",provider_token="",prices=[{"label":"Story access","amount":stars}],start_parameter="package")
        return
    if chat_library.message(c,uid,chat,m.get("text",""),call): return
    if text and text[0]=="/referral":
        name=call("getMe")["username"]
        call("sendMessage",chat_id=chat,text="Your referral link: https://t.me/"+name+"?start=ref_"+str(uid));return
    if text and text[0]=="/all" and len(text)==2 and text[1] in PLAN_DAYS:
        plan=text[1];offer=business.offers(c,"all").get(plan,{});stars=offer.get("stars") if offer.get("enabled") else None
        ready=any(review.ready(c,r[0]) and controls.sale_open(c,r[0]) for r in c.execute("SELECT id FROM stories WHERE licensed=1"))
        if not controls.payments_open(c,LIVE and bool(miniapp_url())) or not review.configured(c) or not ready or type(stars)!=int or stars<=0:
            call("sendMessage",chat_id=chat,text="All-story offer not available.");return
        if CALENDAR and plan=="monthly" and c.execute("SELECT 1 FROM grants WHERE user_id=? AND story_id='*' AND revoked=0 AND (expires IS NULL OR expires>?)",(uid,int(time.time()))).fetchone():
            call("sendMessage",chat_id=chat,text="You already have an active all-story pass.");return
        order=uuid.uuid4().hex
        with c: c.execute("INSERT INTO orders VALUES(?,?,?,?,?,0)",(order,uid,"*",stars,business.duration(c,plan)))
        call("sendInvoice",chat_id=chat,title="All Stories "+plan,description="Access to eligible licensed stories; "+plan_label(business.duration(c,plan)),payload=order,currency="XTR",provider_token="",prices=[{"label":"All-story access","amount":stars}])
    elif text and text[0]=="/combos":
        active={k:v for k,v in business.offers(c,"combo").items() if v["enabled"]}
        call("sendMessage",chat_id=chat,text=("Combo offers:\n"+"\n".join("/combo "+k+" — "+str(v["stars"])+" Stars" for k,v in active.items()))[:4000] if controls.payments_open(c,LIVE and bool(miniapp_url())) and active else "No combo offers enabled.")
    elif text and text[0]=="/combo" and len(text)==2:
        if not controls.payments_open(c,LIVE and bool(miniapp_url())) or not review.configured(c):
            call("sendMessage",chat_id=chat,text="Payments disabled.");return
        offer=business.offers(c,"combo").get(text[1],{})
        try: order,stars,plan=create_order(c,uid,text[1],offer if offer.get("enabled") else None,MONTH_DAYS)
        except ValueError:
            call("sendMessage",chat_id=chat,text="Combo unavailable.");return
        call("sendInvoice",chat_id=chat,title=("Combo "+text[1])[:32],description="Selected licensed stories; "+plan_label(business.duration(c,plan)),payload=order,currency="XTR",provider_token="",prices=[{"label":"Combo access","amount":stars}])
    elif text and text[0]=="/buy" and len(text)==2:
        if bot_only():call("sendMessage",chat_id=chat,text="Payments disabled. /myplan");return
        offers=review.packages(c,text[1])
        if offers:
            call("sendMessage",chat_id=chat,text="\n".join(x["plan"]+" — "+str(x["stars"])+" Stars: /package "+text[1]+" "+x["plan"] for x in offers));return
        s=c.execute("SELECT * FROM stories WHERE id=? AND licensed=1 AND (EXISTS(SELECT 1 FROM episodes WHERE story_id=stories.id) OR EXISTS(SELECT 1 FROM video_assets WHERE story_id=stories.id))",(text[1],)).fetchone()
        if controls.row(c,text[1])["managed_packages"] or not controls.sale_open(c,text[1]) or not controls.playback_open(c,uid,text[1]):
            call("sendMessage",chat_id=chat,text="No enabled package available.");return
        stars=PRICES.get(text[1])
        if not controls.payments_open(c,LIVE and bool(miniapp_url())) or not review.configured(c) or not s or type(stars)!=int or stars<=0:
            call("sendMessage",chat_id=chat,text="This offer is not available yet.");return
        if CALENDAR and s["plan"]=="monthly" and allowed(c,uid,s["id"]):
            call("sendMessage",chat_id=chat,text="You already have access to this story.");return
        order=uuid.uuid4().hex
        with c:c.execute("INSERT INTO orders VALUES(?,?,?,?,?,0)",(order,uid,s["id"],stars,business.duration(c,s["plan"])))
        call("sendInvoice",chat_id=chat,title=s["title"][:32],description="Story access; "+plan_label(business.duration(c,s["plan"])),payload=order,currency="XTR",provider_token="",prices=[{"label":"Story access","amount":stars}])
    elif text and text[0]=="/subscribe":
        if not RECURRING:
            call("sendMessage",chat_id=chat,text="Recurring subscriptions are not enabled.");return
        try:
            stars=int(os.getenv("RECURRING_ALL_STARS","0"))
            if not c.execute("SELECT 1 FROM stories s JOIN episodes e ON e.story_id=s.id WHERE s.licensed=1 LIMIT 1").fetchone():raise ValueError("No available stories")
            ident=recurring.create(c,uid,stars)
        except ValueError as e:
            call("sendMessage",chat_id=chat,text=str(e));return
        try:
            link=call("createInvoiceLink",title="All Stories 30-day renewal",description="Automatically renews every 30 days at "+str(stars)+" Stars until canceled. Use /cancel_subscription to stop renewal. This is NOT a calendar-month pass.",payload=ident,provider_token="",currency="XTR",prices=[{"label":"30-day recurring access","amount":stars}],subscription_period=recurring.PERIOD)
        except Exception:
            # An unissued or uncertain invoice expires locally after fifteen minutes.
            call("sendMessage",chat_id=chat,text="Invoice creation not confirmed. Try after 15 minutes or contact support.");return
        call("sendMessage",chat_id=chat,text="Optional recurring plan: "+str(stars)+" Stars every 30 days. Pay only if you agree to renewal. Cancel future renewal with /cancel_subscription.",reply_markup={"inline_keyboard":[[{"text":"Review subscription","url":link}]]})
    elif text and text[0]=="/cancel_subscription":
        try:ok=recurring.cancel(c,uid,call)
        except Exception:
            call("sendMessage",chat_id=chat,text="Cancellation not confirmed. Check Telegram subscriptions or contact @toonworldvsm2.");return
        call("sendMessage",chat_id=chat,text="Future renewal canceled. Current paid access lasts until its expiry." if ok else "No managed active subscription found.")
    elif text and text[0]=="/subscription_status":
        rows=c.execute("SELECT state,stars FROM recurring_subscriptions WHERE user_id=? ORDER BY created DESC LIMIT 5",(uid,)).fetchall()
        call("sendMessage",chat_id=chat,text=("\n".join(r["state"]+" — "+str(r["stars"])+" Stars/30 days" for r in rows)) or "No recurring subscription.")
    elif text and text[0]=="/subscriber_channel":
        link=invite(c,uid,call)
        call("sendMessage",chat_id=chat,text="Request access within ten minutes:" if link else "Subscriber channel unavailable or no active all-story pass.",**({"reply_markup":{"inline_keyboard":[[{"text":"Request access","url":link}]]}} if link else {}))
    elif text and text[0]=="/renewal" and len(text)==2 and text[1] in ("on","off"):
        with c:c.execute("INSERT INTO renewal_preferences VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET enabled=excluded.enabled",(uid,int(text[1]=="on")))
        call("sendMessage",chat_id=chat,text="Renewal reminders "+text[1]+". No automatic charge.")
    elif text and text[0]=="/studio_status":
        if not business.can(c,uid,"reports"):
            call("sendMessage",chat_id=chat,text="Admin only.");return
        root=Path(os.getenv("STUDIO_ROOT","/data/studio"))
        counts={}
        for file in root.glob("own-*/*/state.json"):
            try:
                state=json.loads(file.read_text())["status"]
                counts[state]=counts.get(state,0)+1
            except Exception: continue
        call("sendMessage",chat_id=chat,text="Original studio: "+json.dumps(counts))
    elif text and text[0]=="/platforms":
        call("sendMessage",chat_id=chat,text="Official creator portals (external login only):",reply_markup={"inline_keyboard":[[{"text":"Pocket FM Partner","url":"https://partner.pocketfm.com/"}],[{"text":"Kuku FM Creator Program","url":"https://kalakaar.kukufm.com/"}]]})
    elif text and text[0]=="/paysupport":
        call("sendMessage",chat_id=chat,text="Payment support: @toonworldvsm2")
    elif text and text[0]=="/catalogue":
        rows=c.execute("SELECT id,title FROM stories WHERE licensed=1").fetchall()
        call("sendMessage",chat_id=chat,text=("Available offers:\n"+"\n".join(r["title"]+" /buy "+r["id"] for r in rows))[:4000] if rows else "No offers available yet.")
    else:
        call("sendMessage",chat_id=chat,text="Command not recognized. Use /menu for the main navigation.",**({"reply_markup":{"inline_keyboard":[[{"text":"Open Story Universe","web_app":{"url":URL}}]]}} if URL else {}))
if __name__=="__main__":
    Path(DB).parent.mkdir(parents=True,exist_ok=True)
    bot_heartbeat.reset()
    c=connect(DB);init(c);offset=0
    try:native_menu.register_commands(call)
    except Exception:print("Command menu registration not confirmed",flush=True)
    while True:
        try:
            updates=call("getUpdates",offset=offset,timeout=25,allowed_updates=["message","pre_checkout_query","chat_join_request","channel_post","callback_query"])
            for u in updates:
                try:handle(u,c)
                except Exception as e:
                    c.rollback()
                    print("Update failed:",u.get("update_id"),type(e).__name__,flush=True)
                    # Financial/ingestion updates must remain retryable. An interactive UI failure must not block later customers.
                    msg=u.get("message",{})
                    if any(k in u for k in ("channel_post","pre_checkout_query","chat_join_request")) or any(k in msg for k in ("successful_payment","refunded_payment")):raise
                    if msg.get("chat",{}).get("type")=="private":
                        try:call("sendMessage",chat_id=msg["chat"]["id"],text="Request failed. Use /menu to try again.")
                        except Exception:pass
                offset=u["update_id"]+1
            bot_heartbeat.mark()
        except Exception as e:
            print(type(e).__name__,flush=True);time.sleep(5)
