"""Telegram long-polling storefront. Stars prices explicitly configured by operator."""
import os,json,time,uuid,urllib.request
from pathlib import Path
from store import connect,init,settle,refund
TOKEN=os.environ["TELEGRAM_BOT_TOKEN"]
URL=os.environ["MINIAPP_URL"]
DB=os.getenv("STORY_DB","data/store.db")
LIVE=os.getenv("LIVE_PAYMENTS_ENABLED","false").lower()=="true"
PRICES=json.loads(os.getenv("STAR_PRICES_JSON","{}"))
ALL_PRICES=json.loads(os.getenv("ALL_PLAN_STARS_JSON","{}"))
def call(method,**data):
    req=urllib.request.Request("https://api.telegram.org/bot"+TOKEN+"/"+method,data=json.dumps(data).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=40) as r: result=json.load(r)
    if not result["ok"]: raise RuntimeError(method)
    return result["result"]
def handle(u,c):
    if "pre_checkout_query" in u:
        q=u["pre_checkout_query"]
        row=c.execute("SELECT o.* FROM orders o WHERE o.id=? AND o.user_id=? AND o.stars=? AND o.paid=0 AND EXISTS(SELECT 1 FROM stories s JOIN episodes e ON e.story_id=s.id WHERE s.licensed=1 AND (o.story_id=s.id OR o.story_id='*'))",(q["invoice_payload"],q["from"]["id"],q["total_amount"])).fetchone()
        ok=bool(LIVE and row and q["currency"]=="XTR")
        call("answerPreCheckoutQuery",pre_checkout_query_id=q["id"],ok=ok,**({} if ok else {"error_message":"Order unavailable"}))
        return
    m=u.get("message",{})
    if m.get("chat",{}).get("type")!="private": return
    uid=m["from"]["id"]; chat=m["chat"]["id"]
    if "refunded_payment" in m:
        p=m["refunded_payment"]
        if p["currency"]=="XTR": refund(c,p["telegram_payment_charge_id"],uid)
        return
    if "successful_payment" in m:
        p=m["successful_payment"]
        if p["currency"]=="XTR" and settle(c,p["invoice_payload"],uid,p["total_amount"],p["telegram_payment_charge_id"]):
            call("sendMessage",chat_id=chat,text="Payment received. Open My Library in the app.")
        else: call("sendMessage",chat_id=chat,text="Payment needs support review. Contact @toonworldvsm2.")
        return
    text=m.get("text","").split()
    if text and text[0]=="/start" and len(text)==2 and text[1].startswith("ref_"):
        raw=text[1][4:]
        if raw.isdecimal() and len(raw)<=16 and int(raw)!=uid and not c.execute("SELECT 1 FROM orders WHERE user_id=?",(uid,)).fetchone():
            with c: c.execute("INSERT OR IGNORE INTO referrals VALUES(?,?)",(uid,int(raw)))
    if text and text[0]=="/referral":
        name=call("getMe")["username"]
        call("sendMessage",chat_id=chat,text="Your referral link: https://t.me/"+name+"?start=ref_"+str(uid));return
    if text and text[0]=="/all" and len(text)==2 and text[1] in ("monthly","lifetime"):
        plan=text[1];stars=ALL_PRICES.get(plan)
        ready=c.execute("SELECT 1 FROM stories s JOIN episodes e ON e.story_id=s.id WHERE s.licensed=1 LIMIT 1").fetchone()
        if not LIVE or not ready or type(stars)!=int or stars<=0:
            call("sendMessage",chat_id=chat,text="All-story offer not available.");return
        order=uuid.uuid4().hex
        with c: c.execute("INSERT INTO orders VALUES(?,?,?,?,?,0)",(order,uid,"*",stars,30 if plan=="monthly" else 0))
        call("sendInvoice",chat_id=chat,title="All Stories "+plan,description="Access to eligible licensed stories; monthly means 30 days",payload=order,currency="XTR",provider_token="",prices=[{"label":"All-story access","amount":stars}])
    elif text and text[0]=="/buy" and len(text)==2:
        s=c.execute("SELECT * FROM stories WHERE id=? AND licensed=1 AND EXISTS(SELECT 1 FROM episodes WHERE story_id=stories.id)",(text[1],)).fetchone()
        stars=PRICES.get(text[1])
        if not LIVE or not s or type(stars)!=int or stars<=0:
            call("sendMessage",chat_id=chat,text="This offer is not available yet.");return
        order=uuid.uuid4().hex
        with c:c.execute("INSERT INTO orders VALUES(?,?,?,?,?,0)",(order,uid,s["id"],stars,30 if s["plan"]=="monthly" else 0))
        call("sendInvoice",chat_id=chat,title=s["title"][:32],description="Story access",payload=order,currency="XTR",provider_token="",prices=[{"label":"Story access","amount":stars}])
    elif text and text[0]=="/paysupport":
        call("sendMessage",chat_id=chat,text="Payment support: @toonworldvsm2")
    elif text and text[0]=="/catalogue":
        rows=c.execute("SELECT id,title FROM stories WHERE licensed=1").fetchall()
        call("sendMessage",chat_id=chat,text=("Available offers:\n"+"\n".join(r["title"]+" /buy "+r["id"] for r in rows))[:4000] if rows else "No offers available yet.")
    else:
        call("sendMessage",chat_id=chat,text="Welcome to Tamil Story Universe. /catalogue for offers; /all monthly or /all lifetime for configured packages; /referral for referral link.",reply_markup={"inline_keyboard":[[{"text":"Open Story Universe","web_app":{"url":URL}}]]})
if __name__=="__main__":
    Path(DB).parent.mkdir(parents=True,exist_ok=True)
    c=connect(DB);init(c);offset=0
    while True:
        try:
            for u in call("getUpdates",offset=offset,timeout=25,allowed_updates=["message","pre_checkout_query"]):
                handle(u,c);offset=u["update_id"]+1
        except Exception as e:
            print(type(e).__name__,flush=True);time.sleep(5)
