import base64, hashlib, os, re, time, secrets, json
from pathlib import Path
from flask import Flask, request, jsonify, send_file, abort, session
from store import connect, init, allowed, claim_daily
from datetime import datetime
from zoneinfo import ZoneInfo
from telegram_auth import authenticate
from features import recommendations, support_answer
from rewards import balance,redeem,claim_promo
import gateway, website, media_passes
import email_auth
import sms_auth
import local_assistant
import payment_review as review
import video_library
import owner_controls as controls
import business_controls as business
import media_controls as media_control
import customer_experience as customer
import release_services as release
from playback_access import access_state,guarded_stream
from contextlib import closing

app=Flask(__name__)
from miniapp_mode import bot_only

@app.before_request
def native_health_only():
    if bot_only() and request.path!="/health":
        abort(404)

app.secret_key=os.environ["APP_SECRET"]
if len(app.secret_key)<32: raise RuntimeError("APP_SECRET must be at least 32 characters")
app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=16384)
MINIAPP=Path(__file__).with_name("miniapp.html")
INLINE_HASHES=" ".join(
    "'sha256-"+base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()+"'"
    for text in re.findall(r"<script(?:\s[^>]*)?>(.*?)</script>",MINIAPP.read_text(encoding="utf-8"),re.S)
    if text.strip()
)
DB=os.getenv("STORY_DB","data/store.db")
MEDIA=Path(os.getenv("MEDIA_ROOT","data/media")).resolve()
Path(DB).parent.mkdir(parents=True,exist_ok=True)
with connect(DB) as initial:
    init(initial)
def db():
    return connect(DB)
def establish_session(uid,method):
    session.clear();session["uid"]=uid;session["until"]=int(time.time())+3600
    session["sid"]=secrets.token_hex(32);session["method"]=method
    with db() as c: c.execute("INSERT INTO login_sessions VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET session_id=excluded.session_id",(uid,session["sid"]))
def user():
    uid=session.get("uid")
    if not uid or session.get("until",0)<time.time(): abort(401)
    if os.getenv("ONE_SESSION_ENABLED","false").lower()=="true":
        with db() as c:
            row=c.execute("SELECT session_id FROM login_sessions WHERE user_id=?",(uid,)).fetchone()
        if not row or not secrets.compare_digest(row[0],session.get("sid","")): abort(401)
    return uid
@app.after_request
def headers(r):
    r.headers["Cache-Control"]="no-store"
    r.headers["X-Content-Type-Options"]="nosniff"
    r.headers["Referrer-Policy"]="no-referrer"
    return r
@app.get("/")
def index():
    if website.web():
        return app.view_functions["browse"]()
    response=send_file(MINIAPP)
    response.headers["Content-Security-Policy"]=(
        "default-src 'self'; img-src 'self' blob:; base-uri 'none'; object-src 'none'; form-action 'self'; "
        "style-src 'self' 'unsafe-inline'; script-src 'self' https://telegram.org "+INLINE_HASHES
    )
    return response
@app.get("/assets/commerce.js")
def commerce_script():
    return send_file(MINIAPP.with_name("commerce.js"))

@app.get("/health")
def health():
    try:
        with closing(db()) as c:c.execute("SELECT 1 FROM stories LIMIT 1").fetchone()
    except Exception:return {"status":"unavailable"},503
    return {"status":"ok"}
@app.post("/login")
def login():
    try:
        body=request.get_json(silent=True)
        token=os.getenv("TELEGRAM_BOT_TOKEN","")
        uid=authenticate(body.get("initData") if isinstance(body,dict) else None,token)
    except (ValueError,KeyError): abort(401)
    establish_session(uid,"telegram")
    return {"ok":True}
@app.post("/api/email/<purpose>/start")
def email_start(purpose):
    if os.getenv("EMAIL_LOGIN_ENABLED","false")!="true": abort(404)
    if purpose not in ("link","login") and not (purpose=="register" and website.web() and os.getenv("WEB_SIGNUP_ENABLED")=="true"):abort(404)
    v=action()
    uid=user() if purpose=="link" else None
    if purpose=="link" and session.get("method")!="telegram": abort(403)
    try:
        email=email_auth.address(v.get("email"))
        with db() as c: ident,code=email_auth.start(c,email,purpose,os.environ["EMAIL_OTP_KEY"],uid)
        if ident:
            try: email_auth.send_code(os.environ,email,code)
            except Exception: app.logger.warning("Email delivery not confirmed")
        return {"challenge":ident or secrets.token_urlsafe(24)}
    except (ValueError,KeyError): abort(400)
@app.post("/api/email/<purpose>/finish")
def email_finish(purpose):
    if os.getenv("EMAIL_LOGIN_ENABLED","false")!="true": abort(404)
    if purpose not in ("link","login") and not (purpose=="register" and website.web() and os.getenv("WEB_SIGNUP_ENABLED")=="true"):abort(404)
    v=action();uid=user() if purpose=="link" else None
    if purpose=="link" and session.get("method")!="telegram": abort(403)
    with db() as c:
        verified=email_auth.finish(c,v.get("challenge"),v.get("code"),purpose,os.environ["EMAIL_OTP_KEY"],uid)
    if not verified: abort(401)
    if purpose in ("login","register"):
        if str(verified)==os.getenv("ADMIN_TELEGRAM_ID",""): abort(403)
        establish_session(verified,"email")
    return {"ok":True}
@app.post("/api/sms/<purpose>/start")
def sms_start(purpose):
    if os.getenv("SMS_LOGIN_ENABLED","false")!="true" or purpose not in ("link","login"): abort(404)
    v=action();uid=user() if purpose=="link" else None
    if purpose=="link" and session.get("method")!="telegram": abort(403)
    try:
        with db() as c: ident=sms_auth.begin(c,v.get("phone"),purpose,uid)
        return {"challenge":ident or secrets.token_urlsafe(24)}
    except ValueError: abort(400)
    except Exception:
        app.logger.warning("SMS delivery not confirmed");abort(503)
@app.post("/api/sms/<purpose>/finish")
def sms_finish(purpose):
    if os.getenv("SMS_LOGIN_ENABLED","false")!="true" or purpose not in ("link","login"): abort(404)
    v=action();uid=user() if purpose=="link" else None
    if purpose=="link" and session.get("method")!="telegram": abort(403)
    try:
        with db() as c: verified=sms_auth.finish(c,v.get("challenge"),v.get("code"),purpose,uid)
    except Exception:
        app.logger.warning("SMS verification not confirmed");abort(503)
    if not verified:abort(401)
    if purpose=="login":
        if str(verified)==os.getenv("ADMIN_TELEGRAM_ID",""):abort(403)
        establish_session(verified,"sms")
    return {"ok":True}
@app.get("/api/stories")
def stories():
    uid=user()
    from miniapp_mode import miniapp_url
    with closing(db()) as c:
        checkout=session.get("method")=="telegram" and controls.payments_open(c,os.getenv("LIVE_PAYMENTS_ENABLED","false").lower()=="true") and bool(miniapp_url()) and review.configured(c)
        return jsonify(customer.catalogue(c,uid,checkout))
@app.get("/api/admin/report")
def admin_report():
    staff("reports")
    with closing(db()) as c:
        totals=dict(c.execute("SELECT (SELECT COUNT(*) FROM stories) stories,(SELECT COUNT(*) FROM episodes) episodes,(SELECT COUNT(*) FROM orders WHERE paid=1) paid_orders,(SELECT COALESCE(SUM(stars),0) FROM orders WHERE paid=1) gross_stars,(SELECT COUNT(*) FROM refunds) refund_receipts").fetchone())
        return {**totals,"reviewed_sales":review.reviewed_sales(c)}

@app.post("/api/checkin")
def checkin():
    uid=user()
    if request.headers.get("X-Story-Action")!="checkin": abort(403)
    day=datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    with db() as c:
        return {"points":claim_daily(c,uid,day),"day":day}
def action():
    if request.headers.get("X-Story-Action")!="library": abort(403)
    value=request.get_json(silent=True)
    if not isinstance(value,dict): abort(400)
    return value

@app.get("/api/library")
def library():
    uid=user()
    with db() as c:
        return {"favourites":[r[0] for r in c.execute("SELECT story_id FROM favourites WHERE user_id=?",(uid,))],
          "progress":[dict(r) for r in c.execute("SELECT story_id,episode,seconds,updated FROM progress WHERE user_id=? ORDER BY updated DESC LIMIT 200",(uid,))], "recent":customer.recent(c,uid)}
@app.post("/api/favourite")
def favourite():
    uid=user();v=action();sid=v.get("story_id")
    if not isinstance(sid,str) or type(v.get("enabled")) is not bool: abort(400)
    with db() as c:
        if not c.execute("SELECT 1 FROM stories WHERE id=?",(sid,)).fetchone(): abort(404)
        if v["enabled"]: c.execute("INSERT OR IGNORE INTO favourites VALUES(?,?)",(uid,sid))
        else: c.execute("DELETE FROM favourites WHERE user_id=? AND story_id=?",(uid,sid))
    return {"ok":True}
@app.post("/api/progress")
def progress():
    uid=user();v=action()
    try:
        with closing(db()) as c:customer.save(c,uid,v.get("story_id"),v.get("kind","audio"),v.get("episode"),v.get("seconds"),v.get("completed",False))
    except ValueError:abort(400)
    except PermissionError:abort(403)
    except LookupError:abort(404)
    return {"ok":True}
@app.get("/api/next/<sid>/<kind>/<int:number>")
def next_media(sid,kind,number):
    uid=user()
    try:
        with closing(db()) as c:return {"next":customer.next_episode(c,uid,sid,kind,number)}
    except ValueError:abort(400)
    except PermissionError:abort(403)
    except LookupError:abort(404)
@app.get("/api/episode-progress/<sid>/<kind>/<int:number>")
def episode_progress(sid,kind,number):
    uid=user()
    if kind not in ("audio","video"):abort(400)
    with closing(db()) as c:
        if not media_allowed(c,uid,sid,kind,number,False):abort(403)
        table="visible_audio" if kind=="audio" else "visible_video"
        if not c.execute("SELECT 1 FROM "+table+" WHERE story_id=? AND number=?",(sid,number)).fetchone():abort(404)
        row=c.execute("SELECT seconds,completed FROM playback_history WHERE user_id=? AND story_id=? AND kind=? AND episode=?",(uid,sid,kind,number)).fetchone()
        if row:return dict(row)
        if kind=="audio":
            row=c.execute("SELECT seconds FROM progress WHERE user_id=? AND story_id=? AND episode=?",(uid,sid,number)).fetchone()
        return {"seconds":row[0] if row else 0,"completed":0}
@app.get("/api/previous/<sid>/<kind>/<int:number>")
def previous_media(sid,kind,number):
    uid=user()
    try:
        with closing(db()) as c:
            return {"previous":customer.next_episode(c,uid,sid,kind,number,direction=-1)}
    except ValueError:abort(400)
    except PermissionError:abort(403)
    except LookupError:abort(404)
@app.post("/api/request")
def story_request():
    uid=user();v=action();title=v.get("title")
    if not isinstance(title,str) or not 1<=len(title.strip())<=150: abort(400)
    with db() as c:
        if c.execute("SELECT COUNT(*) FROM requests WHERE user_id=? AND status='open'",(uid,)).fetchone()[0]>=20: abort(429)
        c.execute("INSERT OR IGNORE INTO requests(user_id,title,created) VALUES(?,?,?)",(uid,title.strip(),int(time.time())))
    return {"ok":True}
@app.get("/api/trending")
def trending():
    user()
    with db() as c:
        return jsonify([dict(r) for r in c.execute("SELECT s.id,s.title,COUNT(DISTINCT p.user_id) listeners FROM stories s JOIN progress p ON p.story_id=s.id WHERE s.licensed=1 AND p.updated>=? GROUP BY s.id,s.title HAVING COUNT(DISTINCT p.user_id)>=3 ORDER BY listeners DESC LIMIT 20",(int(time.time())-7*86400,))])
@app.get("/api/admin/queue")
def admin_queue():
    staff("reports")
    with db() as c:
        return {"requests":[dict(r) for r in c.execute("SELECT id,title,status,created FROM requests ORDER BY created DESC LIMIT 200")],
          "missing":[dict(r) for r in c.execute("SELECT x.story_id,x.number FROM expected_episodes x LEFT JOIN episodes e ON e.story_id=x.story_id AND e.number=x.number WHERE e.number IS NULL ORDER BY x.story_id,x.number LIMIT 1000")]}
@app.get("/api/recommendations")
def recommend():
    uid=user()
    with db() as c:
        rows=recommendations(c,uid)
        genres=[r[0] for r in c.execute("SELECT DISTINCT s.genre FROM favourites f JOIN stories s ON s.id=f.story_id WHERE f.user_id=? AND s.genre IS NOT NULL LIMIT 10",(uid,))]
        if local_assistant.enabled() and local_assistant.claim(c,uid):rows=local_assistant.rerank(rows,genres)
        return jsonify(rows)
@app.get("/api/people")
def people():
    user()
    field=request.args.get("kind","author")
    if field not in ("author","studio"): abort(400)
    with db() as c:
        return jsonify([dict(r) for r in c.execute(f"SELECT {field} name,COUNT(*) stories FROM stories WHERE {field} IS NOT NULL AND {field}<>'' GROUP BY {field} ORDER BY {field} LIMIT 500")])
@app.get("/api/support")
def support():
    user()
    return {"answer":support_answer(request.args.get("topic",""))}
@app.post("/api/support/question")
def support_question():
    uid=user();v=action();question=v.get("question")
    if not isinstance(question,str) or not 1<=len(question)<=400:abort(400)
    if not local_assistant.enabled():return {"answer":support_answer("")}
    with db() as c:
        if not local_assistant.claim(c,uid):abort(429)
    return {"answer":local_assistant.support(question)}
@app.get("/api/notifications")
def notification_state():
    uid=user()
    with db() as c:
        row=c.execute("SELECT enabled FROM notification_preferences WHERE user_id=?",(uid,)).fetchone()
        return {"enabled":bool(row and row[0])}
@app.post("/api/notifications")
def notification_set():
    uid=user();v=action()
    if type(v.get("enabled")) is not bool: abort(400)
    with db() as c:
        c.execute("INSERT INTO notification_preferences VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET enabled=excluded.enabled,since=CASE WHEN notification_preferences.enabled=excluded.enabled THEN notification_preferences.since ELSE excluded.since END",(uid,int(v["enabled"]),int(time.time())))
    return {"enabled":v["enabled"]}
@app.get("/api/rewards")
def rewards_view():
    uid=user()
    with db() as c:
        return {"points":balance(c,uid),"enabled":os.getenv("REWARDS_ENABLED","false")=="true","offers":[dict(r) for r in c.execute("SELECT o.story_id,s.title,o.points,o.days FROM reward_offers o JOIN stories s ON s.id=o.story_id WHERE o.enabled=1 AND s.licensed=1 AND EXISTS(SELECT 1 FROM episodes e WHERE e.story_id=s.id)")]}
@app.post("/api/rewards/redeem")
def rewards_redeem():
    uid=user();v=action()
    if os.getenv("REWARDS_ENABLED","false")!="true": abort(403)
    if not isinstance(v.get("story_id"),str): abort(400)
    try:
        with db() as c: return {"points":redeem(c,uid,v["story_id"])}
    except ValueError as e: return {"error":str(e)},400
@app.post("/api/trial")
def start_trial():
    from rewards import claim_trial
    uid=user()
    data=action()
    with closing(db()) as c:
        try:return claim_trial(c,uid,data.get("story"))
        except ValueError as e:return {"error":str(e)},400

@app.route("/api/owner/promotions",methods=["GET","POST"])
def promotions():
    from rewards import manage_promotion
    actor=owner_user()
    with closing(db()) as c:
        if request.method=="GET":
            gifts=c.execute("""SELECT id,story_id,days,expires FROM gift_codes JOIN promo_codes USING(digest)
                WHERE enabled=1 AND expires>? AND NOT EXISTS(
                SELECT 1 FROM promo_claims WHERE digest=gift_codes.digest) ORDER BY expires LIMIT 100""",(int(time.time()),))
            return {"trials":dict(c.execute("SELECT story_id,days FROM trial_offers")),
                    "gifts":[dict(r) for r in gifts],"trial_enabled":os.getenv("TRIALS_ENABLED")=="true",
                    "gift_enabled":os.getenv("PROMOS_ENABLED")=="true"}
        try:return manage_promotion(c,actor,action())
        except ValueError as e:return {"error":str(e)},400

@app.post("/api/promo")
def promo_redeem():
    uid=user();v=action()
    if os.getenv("PROMOS_ENABLED","false")!="true": abort(403)
    try:
        with db() as c: return {"story_id":claim_promo(c,uid,v.get("code"))}
    except ValueError: return {"error":"Code unavailable or already claimed"},400
def staff(permission="review"):
    uid=user()
    if session.get("method")!="telegram":abort(403)
    with closing(db()) as c:
        if not business.can(c,uid,permission):abort(403)
    return uid
def owner_user():
    uid=staff()
    if review.role(uid)!="owner":abort(403)
    return uid
@app.get("/covers/<sid>.jpg")
def cover_thumbnail(sid):
    import cover_art
    with closing(db()) as c:
        row=cover_art.public(c,sid)
    if not row:abort(404)
    return app.response_class(row[0],mimetype="image/jpeg")

@app.post("/api/owner/covers/<sid>")
def publish_cover(sid):
    import cover_art
    uid=owner_user()
    if request.headers.get("X-Story-Action")!="library":abort(403)
    request.max_content_length=2*1024**2+16384
    image=request.files.get("cover")
    if not image:abort(400)
    try:
        with closing(db()) as c:cover_art.save(c,uid,sid,request.form.get("rights"),image.read(2*1024**2+1))
    except ValueError as exc:return {"error":str(exc)},400
    return {"ok":True}

import integration_panel
integration_panel.install(app,db,owner_user,action)

@app.get("/api/owner/staff")
def owner_staff_list():
    uid=owner_user()
    with closing(db()) as c:return jsonify(business.staff_list(c,uid))
@app.post("/api/owner/staff")
def owner_staff_change():
    uid=owner_user();v=action()
    try:
        with closing(db()) as c:business.set_staff(c,uid,v.get("user_id"),v.get("permissions"))
    except ValueError as e:return {"error":str(e)},400
    return {"ok":True}
@app.get("/api/owner/offers")
def owner_offers():
    owner_user()
    with closing(db()) as c:return {k:business.offers(c,k) for k in ("all","combo")}
@app.post("/api/owner/offers")
def owner_offer_change():
    uid=owner_user();v=action()
    try:
        with closing(db()) as c:business.set_offer(c,uid,v.get("kind"),v.get("key"),v.get("plan"),v.get("stars"),v.get("stories"),v.get("enabled"))
    except ValueError as e:return {"error":str(e)},400
    return {"ok":True}
@app.get("/api/owner/audit")
def owner_audit():
    uid=owner_user()
    with closing(db()) as c:return jsonify(business.audit_rows(c,uid))
@app.post("/api/owner/series/new")
def owner_new_series():
    uid=owner_user();v=action()
    try:
        with closing(db()) as c:sid=media_control.create_series(c,uid,v.get("title"),v.get("kind"),v.get("reference"))
    except ValueError as e:return {"error":str(e)},400
    return {"story_id":sid}
@app.get("/api/owner/media/<sid>/<kind>/<int:number>/versions")
def owner_versions(sid,kind,number):
    from episode_versions import list_versions
    uid=owner_user()
    with closing(db()) as c:return jsonify(list_versions(c,uid,sid,kind,number))
@app.get("/api/owner/media/queue")
def owner_media_queue():
    uid=owner_user()
    with closing(db()) as c:return jsonify(media_control.review_queue(c,uid))
@app.get("/api/owner/intake")
def owner_intake():
    import intake_ops
    owner_user()
    with closing(db()) as c:
        cursor=request.args.get("before")
        if cursor is not None and not re.fullmatch(r"[1-9][0-9]{0,17}",cursor):abort(400)
        rows=c.execute("""SELECT i.rowid AS position,b.due AS retry_at,i.chat,i.message,i.caption,i.state,i.reason,
                          k.kind, r.message IS NOT NULL AS retryable, p.vault AS reserved_archive
                          FROM telegram_inbox i LEFT JOIN vault_media_kind k USING(chat,message)
                          LEFT JOIN intake_retryable r USING(chat,message)
                          LEFT JOIN intake_copy_reservations p USING(chat,message)
                          LEFT JOIN intake_backoff b USING(chat,message)
                          WHERE i.rowid < ? ORDER BY i.rowid DESC LIMIT 101""",
                       (int(cursor) if cursor else 2**63-1,)).fetchall()
        return {"enabled":intake_ops.globally_enabled(c),"items":[dict(r) for r in rows[:100]],
                "before":rows[99]["position"] if len(rows)>100 else None,
                "counts":dict(c.execute("SELECT state,COUNT(*) FROM telegram_inbox GROUP BY state").fetchall())}
@app.post("/api/owner/intake")
def owner_intake_change():
    import intake_ops
    uid=owner_user();v=action()
    try:
        with closing(db()) as c:
            operation=v.get("operation")
            if operation=="global":intake_ops.set_global(c,uid,v.get("enabled"))
            elif operation=="cancel":intake_ops.cancel(c,uid,v.get("chat"),v.get("message"))
            elif operation=="retry":intake_ops.retry(c,uid,v.get("chat"),v.get("message"))
            elif operation=="reconcile":
                from telegram_vault import reconcile_copy
                reconcile_copy(c,uid,v.get("chat"),v.get("message"),v.get("archive_message"))
            else:raise ValueError("Unknown intake operation")
    except ValueError as e:return {"error":str(e)},400
    except (OSError,RuntimeError):return {"error":"Archive verification unavailable"},503
    return {"ok":True}
@app.get("/api/owner/studio")
def owner_studio():
    owner_user()
    enabled=os.getenv("STUDIO_ENABLED")=="true"
    if not enabled:return {"enabled":False,"jobs":[]}
    import studio
    return {"enabled":True,"jobs":studio.job_list(),"publish_enabled":os.getenv("STUDIO_PUBLISH_ENABLED")=="true"}

def studio_input():
    owner_user()
    if os.getenv("STUDIO_ENABLED")!="true":abort(404)
    request.max_content_length=512*1024
    return action()

@app.post("/api/owner/studio")
def owner_studio_create():
    import studio
    v=studio_input()
    rights=v.get("rights_reference")
    try:
        if not rights:raise ValueError("Record an original rights reference")
        job=studio.queue(v.get("title"),v.get("bible"),v.get("episode"),v.get("script") or None,rights,v.get("plan"))
    except FileExistsError:return {"error":"Episode already exists in Studio"},409
    except ValueError as e:return {"error":str(e)},400
    return studio.job_details(job),201

@app.get("/api/owner/studio/<sid>/<int:number>")
def owner_studio_job(sid,number):
    import studio
    owner_user()
    if os.getenv("STUDIO_ENABLED")!="true":abort(404)
    try:return studio.job_details(studio.find_job(sid,number),include_script=True)
    except (ValueError,LookupError):abort(404)

@app.post("/api/owner/studio/<sid>/<int:number>")
def owner_studio_change(sid,number):
    import studio
    v=studio_input()
    op=v.get("operation")
    if op=="publish" and (os.getenv("STUDIO_PUBLISH_ENABLED")!="true" or v.get("review_confirmed") is not True):
        abort(403)
    try:
        job=studio.find_job(sid,number)
        if op=="plan":
            import universe
            universe.save(job,v.get("plan"))
        else:studio.transition(job,op,v.get("script"))
        return studio.job_details(job)
    except LookupError:abort(404)
    except (ValueError,FileNotFoundError) as e:return {"error":str(e) if isinstance(e,ValueError) else "Studio artifact unavailable"},400

@app.get("/api/owner/studio/<sid>/<int:number>/audio")
def owner_studio_audio(sid,number):
    import studio
    owner_user()
    if os.getenv("STUDIO_ENABLED")!="true":abort(404)
    try:
        job=studio.find_job(sid,number)
        if studio.job_details(job)["audio_ready"]:
            with (job/"audio.mp3").open("rb") as audio:
                import io
                source=io.BytesIO(audio.read(64*1024*1024+1))
            if source.getbuffer().nbytes<=64*1024*1024:
                return send_file(source,mimetype="audio/mpeg",download_name="studio-preview.mp3",conditional=True)
    except (ValueError,LookupError,FileNotFoundError):pass
    abort(404)
@app.get("/api/owner/media/<sid>")
def owner_media(sid):
    import intake_ops
    uid=owner_user()
    try:
        with closing(db()) as c:
            kind=request.args.get("kind","audio")
            return {"route":media_control.route_detail(c,uid,sid),"sources":media_control.source_list(c,uid,sid),
                    "previews":release.preview_list(c,sid),"intake_enabled":intake_ops.enabled(c,sid),
                    "gaps":intake_ops.gaps(c,sid,kind),
                    "episodes":media_control.inventory(c,uid,sid,kind,request.args.get("start",1,type=int),request.args.get("end",100,type=int))}
    except ValueError as e:return {"error":str(e)},400
@app.post("/api/owner/media/<sid>")
def owner_media_change(sid):
    uid=owner_user();v=action()
    try:
        with closing(db()) as c:
            if v.get("field")=="route":media_control.set_route(c,uid,sid,v.get("chat"),v.get("reference"))
            elif v.get("field")=="intake":
                from intake_ops import set_enabled
                set_enabled(c,uid,sid,v.get("enabled"))
            elif v.get("field")=="source":media_control.set_source(c,uid,sid,v.get("chat"),v.get("alias"),v.get("reference"),v.get("enabled"))
            elif v.get("field")=="license":media_control.license_series(c,uid,sid,v.get("enabled"))
            elif v.get("field")=="replace":
                from episode_versions import replace_from_queue
                replace_from_queue(c,uid,sid,v.get("kind"),v.get("number"),v.get("chat"),v.get("message"),v.get("reason"))
            elif v.get("field")=="rollback":
                from episode_versions import rollback
                rollback(c,uid,sid,v.get("kind"),v.get("number"),v.get("version_id"),v.get("reason"))
            elif v.get("field")=="preview":release.set_preview(c,uid,sid,v.get("kind"),v.get("number"),v.get("enabled"))
            elif v.get("field")=="episode":media_control.hide_episode(c,uid,sid,v.get("kind"),v.get("number"),v.get("hidden"),v.get("reason"))
            else:raise ValueError("Unknown media control")
    except ValueError as e:return {"error":str(e)},400
    except (OSError,RuntimeError):return {"error":"Channel verification unavailable"},503
    return {"ok":True}
@app.get("/api/owner/series")
def owner_series():
    uid=owner_user()
    try:
        with closing(db()) as c:return controls.list_series(c,uid,request.args.get("q",""),request.args.get("page",0,type=int))
    except ValueError as e:return {"error":str(e)},400
@app.get("/api/owner/series/<sid>")
def owner_detail(sid):
    uid=owner_user()
    try:
        with closing(db()) as c:return controls.detail(c,uid,sid)
    except ValueError as e:return {"error":str(e)},400
@app.post("/api/owner/series/<sid>")
def owner_change(sid):
    uid=owner_user();v=action()
    try:
        with closing(db()) as c:
            field=v.get("field")
            if field=="plan":controls.set_plan(c,uid,sid,v.get("plan"),v.get("enabled"))
            elif field=="customer":controls.block(c,uid,sid,v.get("customer"),v.get("enabled"),v.get("reason"))
            else:controls.update(c,uid,sid,field,v.get("value"))
    except ValueError as e:return {"error":str(e)},400
    return {"ok":True}
@app.get("/api/owner/payments")
def owner_payment_state():
    owner_user()
    hard=any(os.getenv(key,"false").lower()=="true" for key in ("LIVE_PAYMENTS_ENABLED","WEB_CHECKOUT_ENABLED","MANUAL_UPI_ENABLED"))
    with closing(db()) as c:return {"enabled":controls.payments_open(c,hard),"server_enabled":hard}
@app.post("/api/owner/payments/refund")
def owner_payment_refund():
    from telegram_vault import api
    actor=owner_user();v=action()
    try:
        with closing(db()) as c:
            return {"state":review.request_refund(c,actor,v.get("order_id"),v.get("reason"),api)}
    except ValueError as e:return {"error":str(e)},400
@app.get("/api/owner/payments/refund")
def owner_refund_queue():
    owner_user()
    with closing(db()) as c:
        rows=c.execute("""SELECT p.order_id,p.stars,p.state,r.requested_at,r.reason
                          FROM payment_review p LEFT JOIN payment_refund_requests r USING(order_id)
                          ORDER BY p.received DESC LIMIT 100""")
        return {"enabled":os.getenv("STARS_REFUNDS_ENABLED")=="true","receipts":[dict(r) for r in rows]}
@app.post("/api/owner/payments")
def owner_payment_change():
    uid=owner_user();v=action()
    try:
        with closing(db()) as c:controls.set_payments(c,uid,v.get("enabled"))
    except ValueError as e:return {"error":str(e)},400
    return {"ok":True}
@app.get("/api/packages/<sid>")
def series_packages(sid):
    user()
    with db() as c:return jsonify(review.packages(c,sid))
@app.post("/api/admin/package")
def set_series_package():
    uid=staff("pricing");v=action()
    try:
        with db() as c:state=review.set_package(c,uid,v.get("story_id"),v.get("plan"),v.get("rupees"),v.get("stars"))
    except ValueError as e:return {"error":str(e)},400
    return {"ok":True,"state":state}

@app.get("/api/admin/package")
def pricing_role():
    uid=staff("pricing")
    return {"owner":review.role(uid)=="owner"}

@app.route("/api/owner/prices",methods=["GET","POST"])
def prices():
    uid=owner_user()
    with closing(db()) as c:
        if request.method=="GET":
            return jsonify([dict(r) for r in c.execute("""SELECT p.*,s.title,a.rupees old_inr,a.stars old_stars
                FROM price_proposals p JOIN stories s ON s.id=p.story_id
                LEFT JOIN series_packages a ON a.story_id=p.story_id AND a.plan=p.plan
                ORDER BY p.created LIMIT 100""")])
        data=action()
        try:review.decide_price(c,uid,data.get("id"),data.get("approve"))
        except ValueError as e:return {"error":str(e)},400
        return {"ok":True}

@app.get("/api/offers")
def customer_offers():
    uid=user()
    with closing(db()) as c:return jsonify(release.public_offers(c,uid))
@app.post("/api/checkout")
def mini_checkout():
    from telegram_vault import api as telegram_api
    uid=user();v=action()
    if session.get("method")!="telegram":abort(403)
    try:
        with closing(db()) as c:
            if v.get("kind") in ("all","combo"):return release.global_invoice(c,uid,v.get("kind"),v.get("key"),v.get("stars"),telegram_api)
            return release.invoice(c,uid,v.get("story_id"),v.get("plan"),v.get("stars"),telegram_api)
    except ValueError as e:return {"error":str(e)},400
    except Exception:return {"error":"Invoice creation unconfirmed; check My payments before retrying."},503
@app.get("/api/renewal")
def renewal_status():
    uid=user()
    with closing(db()) as c:
        row=c.execute("SELECT enabled FROM renewal_preferences WHERE user_id=?",(uid,)).fetchone()
        return {"enabled":bool(row and row[0]),"available":os.getenv("RENEWAL_REMINDERS_ENABLED","false")=="true"}
@app.post("/api/renewal")
def renewal_change():
    uid=user();v=action()
    if type(v.get("enabled"))!=bool:abort(400)
    with db() as c:c.execute("INSERT INTO renewal_preferences VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET enabled=excluded.enabled",(uid,int(v["enabled"])))
    return {"enabled":v["enabled"]}
@app.get("/api/tickets")
def my_tickets():
    uid=user()
    with closing(db()) as c:return jsonify(release.my_tickets(c,uid))
@app.post("/api/tickets")
def create_ticket():
    uid=user();v=action()
    try:
        with closing(db()) as c:return {"id":release.ticket(c,uid,v.get("topic"),v.get("message"))}
    except ValueError as e:return {"error":str(e)},400
@app.get("/api/owner/inbox")
def owner_inbox():
    uid=owner_user()
    with closing(db()) as c:return release.inbox(c,uid)
@app.post("/api/owner/inbox")
def owner_reply():
    uid=owner_user();v=action()
    try:
        with closing(db()) as c:release.answer(c,uid,v.get("id"),v.get("reply"))
    except ValueError as e:return {"error":str(e)},400
    return {"ok":True}
@app.get("/api/myorders")
def my_orders():
    from order_status import customer_orders
    uid=user()
    with db() as c:return jsonify(customer_orders(c,uid))
@app.get("/api/admin/payment-exceptions")
def payment_exceptions():
    from order_status import exceptions
    uid=staff()
    with db() as c:return jsonify(exceptions(c,uid))
@app.get("/api/admin/payments")
def payment_queue():
    uid=staff()
    with db() as c:return jsonify(review.pending(c,uid))
@app.post("/api/admin/payment/approve")
def payment_approval():
    uid=staff();v=action()
    try:
        with db() as c:state,customer=review.approve(c,uid,v.get("order_id"))
    except ValueError as e:return {"error":str(e)},400
    return {"state":state}
@app.get("/api/access/<sid>")
def playback_status(sid):
    uid=user()
    with closing(db()) as c: result=access_state(c,uid,sid)
    kind=request.args.get("kind");number=request.args.get("number",type=int)
    if kind in ("audio","video") and number is not None:
        with closing(db()) as c:
            result=media_passes.state(c,uid,sid,kind,number)
            if not media_control.visible(c,sid,kind,number):result["allowed"]=False
    if request.args.get("preview")=="1":
        with closing(db()) as c:result.update(allowed=release.preview_allowed(c,uid,sid,kind,number),expires_at=None)
    result["session_until"]=session["until"]
    return result
def media_allowed(c,uid,sid,kind,number,preview):
    return release.preview_allowed(c,uid,sid,kind,number) if preview else media_passes.state(c,uid,sid,kind,number)["allowed"]
def protected_media(response,uid,sid,kind,number,preview=False,expected=None):
    try:
        return authorize_stream(response,uid,sid,kind,number,preview,expected)
    except BaseException:
        response.close()
        raise
def authorize_stream(response,uid,sid,kind,number,preview,expected):
    with closing(db()) as c:
        grant=media_passes.state(c,uid,sid,kind,number)
        if preview:grant.update(allowed=release.preview_allowed(c,uid,sid,kind,number),expires_at=None)
    if not grant["allowed"]:
        abort(403)
    def current(c):
        if expected is None:
            return media_control.visible(c,sid,kind,number)
        view = "visible_audio" if kind == "audio" else "visible_video"
        return c.execute("SELECT 1 FROM "+view+" WHERE story_id=? AND number=? AND digest=?",
                         (sid,number,expected)).fetchone() is not None
    with closing(db()) as c:
        if not current(c):abort(404)
    deadline=min(session["until"],grant["expires_at"] or session["until"])
    session_id=session.get("sid","")
    single=os.getenv("ONE_SESSION_ENABLED","false").lower()=="true"
    def check():
        try:
            with closing(db()) as c:
                if not media_allowed(c,uid,sid,kind,number,preview) or not current(c):return False
                if single:
                    row=c.execute("SELECT session_id FROM login_sessions WHERE user_id=?",(uid,)).fetchone()
                    if not row or not secrets.compare_digest(row[0],session_id):return False
            return True
        except Exception:return False
    original=response.response
    response.response=guarded_stream(original,check,deadline=deadline)
    response.direct_passthrough=False
    if hasattr(original,"close"):response.call_on_close(original.close)
    return response
@app.get("/api/videos/<sid>")
def videos(sid):
    uid=user()
    with db() as c:
        if not allowed(c,uid,sid):abort(403)
        a=request.args.get("start",1,type=int);b=request.args.get("end",a+9,type=int)
        if not 1<=a<=b<=1000000 or b-a>99:abort(400)
        return jsonify([dict(r) for r in c.execute("SELECT number FROM visible_video WHERE story_id=? AND number BETWEEN ? AND ? ORDER BY number",(sid,a,b)) if media_allowed(c,uid,sid,"video",r["number"],False)])
@app.get("/watch/<sid>/<int:number>")
def watch(sid,number):
    uid=user();preview=request.args.get('preview')=='1'
    with db() as c:
        if not media_allowed(c,uid,sid,"video",number,preview):abort(403)
        item=c.execute("SELECT digest FROM visible_video WHERE story_id=? AND number=?",(sid,number)).fetchone()
        if not item:abort(404)
        try:media=video_library.playback(c,sid,number)
        except (ValueError,OSError,RuntimeError):abort(503)
    return protected_media(gateway.response(media,"video/mp4","episode.mp4"),uid,sid,"video",number,preview,item[0])
@app.get("/api/admin/vault")
def vault_report():
    owner_user()
    with db() as c:
        return {"stored":c.execute("SELECT COUNT(*) FROM telegram_audio").fetchone()[0],"queue":[dict(r) for r in c.execute("SELECT state,COUNT(*) count FROM telegram_inbox GROUP BY state")],"held":[dict(r) for r in c.execute("SELECT caption,state,reason FROM telegram_inbox WHERE state IN ('review','copying') ORDER BY rowid DESC LIMIT 100")]}
@app.get("/api/episodes/<sid>")
def episodes(sid):
    uid=user()
    with db() as c:
        if not allowed(c,uid,sid): abort(403)
        start=request.args.get("start",1,type=int);end=request.args.get("end",start+9,type=int)
        if not 1<=start<=end<=1000000 or end-start>99: abort(400)
        return jsonify([dict(r) for r in c.execute("SELECT number FROM visible_audio WHERE story_id=? AND number BETWEEN ? AND ? ORDER BY number",(sid,start,end)) if media_allowed(c,uid,sid,"audio",r["number"],False)])
@app.get("/listen/<sid>/<int:number>")
def listen(sid,number):
    uid=user();preview=request.args.get('preview')=='1'
    with db() as c:
        if not media_allowed(c,uid,sid,"audio",number,preview): abort(403)
        row=c.execute("SELECT path,digest FROM visible_audio WHERE story_id=? AND number=?",(sid,number)).fetchone()
    if not row: abort(404)
    if row["path"].startswith("telegram:"):
        from telegram_vault import playback
        try:
            with db() as c:
                if not media_allowed(c,uid,sid,"audio",number,preview): abort(403)
                fmt=c.execute("SELECT mime FROM vault_audio_format WHERE story_id=? AND number=?",(sid,number)).fetchone()
                audio=playback(c,sid,number,row["digest"])
        except (ValueError,OSError,RuntimeError): abort(503)
        return protected_media(gateway.response(audio,fmt[0] if fmt else "audio/mpeg","episode.m4a" if fmt and fmt[0]=="audio/mp4" else "episode.mp3"),uid,sid,"audio",number,preview,row["digest"])
    p=(MEDIA/row["path"]).resolve()
    if not p.is_relative_to(MEDIA) or not p.is_file(): abort(404)
    return protected_media(send_file(p,mimetype="audio/mpeg",conditional=True,as_attachment=False),uid,sid,"audio",number,preview)
app.config["INLINE_HASHES"]=INLINE_HASHES
website.install(app,db,user,action,owner_user,staff)

@app.get("/web/library")
def web_library():
    user()
    return MINIAPP.read_text().replace('<script src="https://telegram.org/js/telegram-web-app.js"></script>','')

if __name__=="__main__":
    Path(DB).parent.mkdir(parents=True,exist_ok=True)
    with db() as c: init(c)
    app.run(host="0.0.0.0",port=8091)
