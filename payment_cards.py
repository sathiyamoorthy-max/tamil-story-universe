"""Native Telegram review cards for authentic Stars receipts, not user claims."""
import re
from datetime import datetime
from zoneinfo import ZoneInfo
import payment_review as review
from chat_protection import protect_for
def format_time(ts):
    return datetime.fromtimestamp(ts,ZoneInfo("Asia/Kolkata")).strftime("%d-%m-%Y %H:%M IST") if ts is not None else "Lifetime"
def notify(db,order,call,recipient=None):
    row=db.execute("""SELECT p.*,o.story_id,o.days,COALESCE(s.title,o.story_id) title FROM payment_review p JOIN orders o ON o.id=p.order_id LEFT JOIN stories s ON s.id=o.story_id WHERE p.order_id=?""",(order,)).fetchone()
    if not row or row["state"]!="pending":return
    owner,admins=review.identities(db)
    for actor in ({owner} if owner else set())|admins:
        if actor==row["user_id"] or (recipient is not None and actor!=recipient):continue
        stage=review.role(actor,db)
        text=f"💳 PAYMENT REVIEW\nOrder: {order}\nSeries: {row['title']}\nCustomer: {row['user_id']}\nAmount: {row['stars']} Stars\nProvider receipt: {row['charge']}\nAdmin verification: {'Complete' if row['admin_by'] else 'Pending'}\nOwner confirmation: Pending\nVerify the actual Telegram receipt. Do not rely on screenshots."
        text+="\nValidity: "+("Lifetime" if row["days"]==0 else str(30 if row["days"]==-1 else row["days"])+" days")
        buttons=[]
        if stage=="admin" and not row["admin_by"]:buttons.append([{"text":"✅ Step 1 • Verify payment","callback_data":"pay:ok:"+order}])
        if stage=="owner" and review.role(row["admin_by"],db)=="admin":buttons.append([{"text":"✅ Step 2 • Confirm activation","callback_data":"pay:ok:"+order}])
        buttons.append([{"text":"❌ Hold / reject activation","callback_data":"pay:hold:"+order}])
        try:call("sendMessage",chat_id=actor,text=text,protect_content=protect_for(actor),reply_markup={"inline_keyboard":buttons})
        except Exception:
            if recipient is not None:raise
            continue
def callback(db,q,call):
    data=q.get("data","")
    if not isinstance(data,str) or not data.startswith("pay:"):return False
    uid=q.get("from",{}).get("id");chat=q.get("message",{}).get("chat",{})
    m=re.fullmatch(r"pay:(ok|hold):([a-f0-9]{32})",data)
    if not m or chat.get("type")!="private" or chat.get("id")!=uid or not review.role(uid,db):
        call("answerCallbackQuery",callback_query_id=q["id"],text="Not authorized");return True
    try:
        if m[1]=="hold":
            customer=review.hold(db,uid,m[2]);state="held"
        else:state,customer=review.approve(db,uid,m[2])
        call("answerCallbackQuery",callback_query_id=q["id"],text=state)
        call("sendMessage",chat_id=uid,text="Order "+m[2]+": "+state,protect_content=protect_for(uid))
        if state=="pending":notify(db,m[2],call)
        elif state=="active":call("sendMessage",chat_id=customer,text="✅ Payment approved. Your story access is active. Use /myplan or /library.")
        elif state=="held":call("sendMessage",chat_id=customer,text="Payment activation is on hold. Contact /paysupport for reconciliation or refund. No new access has been granted.")
    except ValueError as exc:call("answerCallbackQuery",callback_query_id=q["id"],text=str(exc)[:180],show_alert=True)
    return True
def plan(db,uid,call):
    rows,pending,held=review.my_plan(db,uid)
    lines=["📚 My Plan"]
    import time
    now=int(time.time())
    lines.extend(str(x["title"])+" — "+format_time(x["expires"])+
                 (f" · {(x['expires']-now+86399)//86400} நாட்கள்" if x["expires"] else "") for x in rows)
    if not rows:lines.append("No active purchases")
    lines.extend([f"Pending reviews: {pending}",f"On hold: {held}"])
    call("sendMessage",chat_id=uid,text="\n".join(lines)[:4000],protect_content=protect_for(uid),reply_markup={"inline_keyboard":[[{"text":"🧾 Payments","callback_data":"nav:orders"},{"text":"🏠 Home","callback_data":"nav:home"}]]})

def orders(db,uid,call):
    from order_status import customer_orders
    labels={"awaiting_admin":"Admin verification pending","awaiting_owner":"Owner verification pending","held":"On hold — contact support","payment_unconfirmed":"Payment not confirmed — do not pay again until reconciled","active":"Approved","expired_or_unavailable":"Expired / unavailable","refunded_or_revoked":"Refunded / revoked","historical_purchase":"Historical purchase"}
    rows=customer_orders(db,uid)
    if not rows:call("sendMessage",chat_id=uid,text="No payment records yet.",protect_content=protect_for(uid),reply_markup={"inline_keyboard":[[{"text":"⬅ Account","callback_data":"nav:account"}]]});return
    lines=["Your recent orders"]
    for row in rows[:10]:
        text=row["title"]+" | "+str(row["stars"])+" Stars\n"+labels[row["state"]]+"\nOrder: "+row["order_id"]
        if row["state"]=="active":text+="\nValid until: "+format_time(row["expires_at"])
        lines.append(text)
    call("sendMessage",chat_id=uid,text="\n\n".join(lines)[:4000],protect_content=protect_for(uid),reply_markup={"inline_keyboard":[[{"text":"⬅ Account","callback_data":"nav:account"}]]})
