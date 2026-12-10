import os, time, secrets, json
from pathlib import Path
from flask import Flask, request, jsonify, send_file, abort, session
from store import connect, init, allowed, claim_daily
from datetime import datetime
from zoneinfo import ZoneInfo
from telegram_auth import authenticate

app=Flask(__name__)
app.secret_key=os.environ["APP_SECRET"]
if len(app.secret_key)<32: raise RuntimeError("APP_SECRET must be at least 32 characters")
app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=16384)
DB=os.getenv("STORY_DB","data/store.db")
MEDIA=Path(os.getenv("MEDIA_ROOT","data/media")).resolve()
Path(DB).parent.mkdir(parents=True,exist_ok=True)
with connect(DB) as initial:
    init(initial)
def db():
    return connect(DB)
def user():
    uid=session.get("uid")
    if not uid or session.get("until",0)<time.time(): abort(401)
    return uid
@app.after_request
def headers(r):
    r.headers["Cache-Control"]="no-store"
    r.headers["X-Content-Type-Options"]="nosniff"
    r.headers["Referrer-Policy"]="no-referrer"
    return r
@app.get("/")
def index():
    return send_file(Path(__file__).with_name("miniapp.html"))
@app.get("/health")
def health():
    return {"status":"ok"}
@app.post("/login")
def login():
    try:
        uid=authenticate(request.get_json()["initData"],os.getenv("TELEGRAM_BOT_TOKEN",""))
    except (ValueError,KeyError,TypeError): abort(401)
    session.clear();session["uid"]=uid;session["until"]=int(time.time())+3600
    return {"ok":True}
@app.get("/api/stories")
def stories():
    uid=user()
    with db() as c:
        return jsonify([dict(r,unlocked=allowed(c,uid,r["id"])) for r in c.execute("SELECT id,title,kind,plan,price,licensed,author,studio,genre FROM stories ORDER BY title")])
@app.get("/api/admin/report")
def admin_report():
    uid=user()
    if str(uid)!=os.getenv("ADMIN_TELEGRAM_ID",""): abort(403)
    with db() as c:
        return dict(c.execute("SELECT (SELECT COUNT(*) FROM stories) stories,(SELECT COUNT(*) FROM episodes) episodes,(SELECT COUNT(*) FROM orders WHERE paid=1) paid_orders,(SELECT COALESCE(SUM(stars),0) FROM orders WHERE paid=1) gross_stars,(SELECT COUNT(*) FROM refunds) refund_receipts").fetchone())

@app.post("/api/checkin")
def checkin():
    uid=user()
    if request.headers.get("X-Story-Action")!="checkin": abort(403)
    day=datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    with db() as c:
        return {"points":claim_daily(c,uid,day),"day":day}
@app.get("/api/episodes/<sid>")
def episodes(sid):
    uid=user()
    with db() as c:
        if not allowed(c,uid,sid): abort(403)
        return jsonify([dict(r) for r in c.execute("SELECT number FROM episodes WHERE story_id=? ORDER BY number",(sid,))])
@app.get("/listen/<sid>/<int:number>")
def listen(sid,number):
    uid=user()
    with db() as c:
        if not allowed(c,uid,sid): abort(403)
        row=c.execute("SELECT path FROM episodes WHERE story_id=? AND number=?",(sid,number)).fetchone()
    if not row: abort(404)
    p=(MEDIA/row["path"]).resolve()
    if not p.is_relative_to(MEDIA) or not p.is_file(): abort(404)
    return send_file(p,mimetype="audio/mpeg",conditional=True,as_attachment=False)
if __name__=="__main__":
    Path(DB).parent.mkdir(parents=True,exist_ok=True)
    with db() as c: init(c)
    app.run(host="0.0.0.0",port=8091)
