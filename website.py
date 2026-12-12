"""Separate first-party web host. Same customer identity and access checks."""
from contextlib import closing
from datetime import datetime
from zoneinfo import ZoneInfo
import json
import os
from pathlib import Path
import time
import sqlite3
from urllib.parse import urlsplit
from flask import abort,request,session,render_template_string,Response
import manual_upi as upi
import campaigns
import webshop
import owner_controls
import payment_review


def web():
    host=os.getenv("WEBSITE_HOST","").lower()
    return bool(host and request.host.lower()==host and host.split(":")[0]!=urlsplit(os.getenv("MINIAPP_URL","")).hostname)


def metrics(db):
    now=int(time.time())
    start=int(datetime.now(ZoneInfo("Asia/Kolkata")).replace(day=1,hour=0,minute=0,second=0,microsecond=0).timestamp())
    active,expired=db.execute("""SELECT COALESCE(SUM(live),0),COUNT(*)-COALESCE(SUM(live),0)
        FROM (SELECT user_id,MAX(expires IS NULL OR expires>?) live FROM grants WHERE revoked=0 GROUP BY user_id)""",(now,)).fetchone()
    sales=db.execute("SELECT COALESCE(SUM(amount),0) FROM web_orders WHERE state='active' AND activated>=?",(start,)).fetchone()[0]
    manual=upi.summary(db,now,start)
    today=int(datetime.now(ZoneInfo("Asia/Kolkata")).replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
    periods=[]
    for label,since in [("Today",today),("7 days",today-6*86400),("30 days",today-29*86400)]:
        orders,paise,customers=db.execute("""SELECT COUNT(*),COALESCE(SUM(amount),0),COUNT(DISTINCT user_id)
            FROM web_orders WHERE state='active' AND activated>=?""",(since,)).fetchone()
        periods.append(dict(period=label,orders=orders,inr=paise/100,customers=customers))
    top_sales=db.execute("""SELECT s.title,COUNT(*) orders,SUM(w.amount)/100.0 inr
        FROM web_orders w JOIN stories s ON w.story=s.id WHERE state='active' AND activated>=?
        GROUP BY w.story ORDER BY inr DESC,s.title LIMIT 10""",(start,))
    goal=db.execute("SELECT value FROM owner_settings WHERE key='goal_inr'").fetchone()
    popular=db.execute("""SELECT s.title,COUNT(DISTINCT p.user_id) audience FROM playback_history p
         JOIN stories s ON p.story_id=s.id WHERE p.updated>=? GROUP BY s.id ORDER BY audience DESC LIMIT 10""",(now-30*86400,))
    expenses=db.execute("SELECT COALESCE(SUM(paise),0) FROM expenses WHERE created>=?",(start,)).fetchone()[0]
    methods=dict(db.execute("""SELECT CASE WHEN u.id IS NULL THEN 'Razorpay' ELSE 'UPI' END method,
            SUM(w.amount)/100.0 FROM web_orders w LEFT JOIN upi_orders u USING(id)
            WHERE state='active' AND activated>=? GROUP BY method""",(start,)))
    episodes=[dict(r) for r in db.execute("""SELECT s.title,p.kind,p.episode,COUNT(DISTINCT p.user_id) audience
        FROM playback_history p JOIN stories s ON s.id=p.story_id WHERE p.updated>=?
        GROUP BY p.story_id,p.kind,p.episode ORDER BY audience DESC,s.title LIMIT 10""",(now-30*86400,))]
    return dict(expenses_inr=expenses/100,methods=methods,episodes=episodes,upi=manual,periods=periods,top_sales=[dict(r) for r in top_sales],active=active,expired=expired,approved_inr=sales/100,goal=int(goal[0]) if goal else 100000,
                popular=[dict(r) for r in popular],delivery=dict(db.execute("SELECT state,count(*) FROM deliveries GROUP BY state")),
                campaigns=[dict(r) for r in db.execute("""SELECT id,story,platform,due,state,views,clicks,measured
                     FROM campaigns ORDER BY due DESC LIMIT 100""")])


def install(app,db,user,action,owner_user,staff):
    template=Path(__file__).with_name("website.html").read_text()
    @app.before_request
    def separate_hosts():
        if web():
            if request.path=="/login" or request.path.startswith(("/api/admin/","/api/owner/","/api/checkout")):abort(404)
        elif request.path.startswith(("/web/","/story/")):abort(404)

    @app.after_request
    def web_headers(r):
        if web():
            r.headers["X-Frame-Options"]="DENY"
            r.headers["Content-Security-Policy"]="default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; style-src 'self' 'unsafe-inline'; script-src 'self' "+app.config["INLINE_HASHES"]
        return r

    @app.get("/web/site.js")
    def script():
        from flask import send_file
        return send_file(Path(__file__).with_name("website.js"))

    @app.get("/story/<sid>")
    @app.get("/web/browse")
    def browse(sid=None):
        page=1 if sid else min(10000,max(1,request.args.get("page",1,type=int)))
        search=request.args.get("q","").strip()[:100]
        with closing(db()) as c:
            rows=c.execute("""SELECT s.id,s.title,EXISTS(SELECT 1 FROM covers cv WHERE cv.sid=s.id) AS cover,s.genre,s.author,p.description,
              (SELECT COUNT(*) FROM visible_audio a WHERE a.story_id=s.id) aud,
              (SELECT COUNT(*) FROM visible_video v WHERE v.story_id=s.id) vid
              FROM stories s LEFT JOIN story_profiles p ON s.id=p.story_id
              LEFT JOIN story_controls t ON s.id=t.story_id WHERE s.licensed=1 AND
              COALESCE(t.archived,0)=0 AND COALESCE(t.playback,1)=1 AND (aud>0 OR vid>0)
              AND (? IS NULL OR s.id=?) AND instr(lower(s.title||' '||COALESCE(s.author,'')||' '||COALESCE(s.genre,'')),lower(?))>0
              ORDER BY s.title,s.id LIMIT 49 OFFSET ?""",(sid,sid,search if sid is None else "",(page-1)*48)).fetchall()
            if sid and not rows:abort(404)
            return render_template_string(template,stories=rows[:48],detail=sid,search=search,page=page,more=len(rows)>48,
                signup=os.getenv("WEB_SIGNUP_ENABLED")=="true",signed=session.get("until",0)>time.time())

    @app.get("/web/session")
    def account():
        uid=user()
        with closing(db()) as c:
            grants,_,_=payment_review.my_plan(c,uid)
            return {"plans":[dict(r) for r in grants],"orders":list(upi.customer_orders(c,uid)),
                    "checkout":webshop.enabled(c),"manual_upi":upi.enabled(c) and not payment_review.role(uid,c)}

    def web_customer():
        uid=user()
        if session.get("method") not in ("email","sms"):abort(403)
        return uid

    @app.post("/web/upi")
    def begin_upi():
        uid=web_customer()
        data=action()
        with closing(db()) as c:
            try:return upi.create(c,uid,data.get("story"),data.get("plan"),data.get("rupees"))
            except ValueError:return {"error":"Check your order history and current offer."},400

    @app.get("/web/upi/<key>/qr")
    def payment_qr(key):
        uid=web_customer()
        with closing(db()) as c:
            try:return Response(upi.qr(c,uid,key),mimetype="image/png")
            except ValueError:abort(404)

    @app.post("/web/upi/<key>/proof")
    def payment_proof(key):
        uid=web_customer()
        if request.headers.get("X-Story-Action")!="library":abort(403)
        if request.mimetype not in ("image/jpeg","image/png"):abort(415)
        # This route alone accepts a larger, raw binary body. No original filename is stored.
        request.max_content_length=upi.MAX_BYTES
        with closing(db()) as c:
            try:return upi.submit(c,uid,key,request.headers.get("X-Order-UTR"),request.get_data())
            except ValueError:return {"error":"Check order, image and UTR. Do not pay again."},400

    @app.get("/api/admin/upi")
    def upi_queue():
        actor=staff()
        with closing(db()) as c:
            try:return upi.queue(c,actor,request.args.get("page",0,type=int),request.args.get("group","review"))
            except ValueError:abort(400)

    @app.post("/api/admin/upi/<key>/proof")
    def review_proof(key):
        actor=staff()
        action()
        with closing(db()) as c:
            try:return Response(upi.view(c,actor,key),mimetype="image/jpeg")
            except ValueError:abort(404)

    @app.post("/api/admin/upi/<key>")
    def review_upi(key):
        actor=staff()
        data=action()
        with closing(db()) as c:
            try:return upi.decide(c,actor,key,data)
            except (ValueError,sqlite3.IntegrityError):
                return {"error":"Check the bank credit, reference, amount and review sequence."},400

    @app.post("/web/logout")
    def logout():
        action()
        with db() as c:
            c.execute("DELETE FROM login_sessions WHERE user_id=? AND session_id=?",(session.get("uid"),session.get("sid")))
        session.clear()
        return {"ok":True}

    @app.post("/web/orders")
    def place_order():
        uid=web_customer()
        data=action()
        with closing(db()) as c:
            try:return webshop.create(c,uid,data["story"],data["plan"],data["rupees"])
            except (ValueError,KeyError):return {"error":"Check your order history and current offer."},400
            except Exception:return {"error":"Order unconfirmed. Check before retrying."},503

    @app.post("/web/events")
    def receive():
        try:
            with closing(db()) as c:webshop.event(c,request.get_data(),request.headers.get("X-Razorpay-Signature",""))
            return {"ok":True}
        except (KeyError,ValueError,TypeError):abort(400)
        except Exception:abort(503)

    @app.route("/api/admin/web-orders",methods=["GET","POST"])
    def web_review():
        actor=staff()
        with closing(db()) as c:
            if request.method=="GET":
                return {"orders":[dict(r) for r in c.execute("""SELECT id,story,user_id,days,amount,state FROM web_orders
                    WHERE state IN ('pending','verified','refund_review','creating','open') ORDER BY created DESC LIMIT 100""")]}
            data=action()
            key=data.get("id")
            if not isinstance(key,str):abort(400)
            try:
                if data.get("operation")=="reconcile":
                    if not webshop.enabled(c):raise ValueError("Disabled")
                    state=webshop.reconcile(c,key)
                    with c:owner_controls.audit(c,actor,"web_recheck",key,{"state":state})
                    return {"state":state}
                if "operation" in data:raise ValueError("Unknown operation")
                return {"state":webshop.approve(c,actor,key)}
            except (ValueError,KeyError,sqlite3.IntegrityError):return {"error":"Verify provider receipt and review sequence."},400
            except Exception:abort(503)

    @app.route("/api/owner/business",methods=["GET","POST"])
    def business():
        actor=owner_user()
        with closing(db()) as c:
            if request.method=="GET":
                import operations
                root=Path(c.execute("PRAGMA database_list").fetchone()[2]).parent
                return {**metrics(c),"operations":operations.report(c,root)}
            item=action()
            op=item.get("operation")
            try:
                if op=="goal":
                    value=item["amount"]
                    if type(value)!=int or not 1<=value<=100000000:raise ValueError()
                    with c:
                        c.execute("INSERT OR REPLACE INTO owner_settings VALUES('goal_inr',?)",(str(value),))
                        owner_controls.audit(c,actor,"goal_inr","month",value)
                elif op=="schedule":
                    key=campaigns.schedule(c,actor,item["story"],item["platform"],item["due"],item["rights"],
                        item.get("asset",""),item.get("episode"))
                    return {"id":key}
                else:campaigns.reconcile(c,actor,item["id"],op,item["evidence"],item.get("views"),item.get("clicks"))
            except (ValueError,TypeError,KeyError,OSError):return {"error":"Check the campaign, rights, schedule and operation."},400
            return {"ok":True}
