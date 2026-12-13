"""Opt-in official campaign queue. A timeout never authorizes a second post."""
import hashlib
import json
import os
import re
import time
import urllib.request
from urllib.parse import urlsplit
from pathlib import Path

import gateway
from owner_controls import owner, audit

PLATFORMS=("telegram","main","wordpress","x","pinterest","facebook","instagram","youtube","shorts")


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS campaigns(
        id TEXT PRIMARY KEY, story TEXT REFERENCES stories(id), platform TEXT,
        payload TEXT, due INTEGER, state TEXT, attempts INTEGER DEFAULT 0,
        remote TEXT, views INTEGER, clicks INTEGER, measured INTEGER);
    CREATE INDEX IF NOT EXISTS campaign_due ON campaigns(state,due);
    """)


def title(db,sid):
    r=db.execute("""SELECT s.title FROM stories s LEFT JOIN story_controls c ON s.id=c.story_id
        WHERE s.id=? AND s.licensed=1 AND coalesce(c.archived,0)=0 AND coalesce(c.playback,1)=1
        AND (EXISTS(SELECT 1 FROM visible_audio WHERE story_id=s.id)
        OR EXISTS(SELECT 1 FROM visible_video WHERE story_id=s.id))""",(sid,)).fetchone()
    if not r:raise ValueError("Unavailable story")
    return r[0]


def caption(name,episode=None):
    line=f" · Ep {episode}" if episode else ""
    return name+line+"\nஇப்போது கேளுங்கள் · Listen on Tamil Story Universe\n#TamilStories #தமிழ்க்கதைகள் #Audiobook"


def schedule(db,actor,sid,platform,due,rights,asset="",episode=None):
    owner(actor)
    if (platform not in PLATFORMS or type(due)!=int or not 0<due<2**40
            or not isinstance(rights,str) or not 1<=len(rights.strip())<=240
            or not isinstance(asset,str) or len(asset)>500):
        raise ValueError("Confirm public promotion rights, platform and UTC schedule")
    if episode is not None and (type(episode)!=int or not 0<episode<=1000000 or not db.execute(
        "SELECT 1 FROM episode_events WHERE story_id=? AND number=?",(sid,episode)).fetchone()):
        raise ValueError("Unknown episode")
    name=title(db,sid)
    data={"title":name,"caption":caption(name,episode),"asset":asset,"episode":episode}
    if platform in ("youtube","shorts"):
        data["sha256"]=gateway.digest(movie(asset,platform))
    key=hashlib.sha256(json.dumps([sid,platform,data,due//86400],sort_keys=True).encode()).hexdigest()
    with db:
        if db.execute("INSERT OR IGNORE INTO campaigns(id,story,platform,payload,due,state) VALUES(?,?,?,?,?,'queued')",
                      (key,sid,platform,json.dumps(data,ensure_ascii=False),due)).rowcount:
            audit(db,actor,"schedule_campaign",key,{"rights":rights,"platform":platform})
    return key


def movie(asset,platform):
    from studio_video import duration
    root=Path(os.environ["PROMO_VIDEO_ROOT"])
    if not root.is_absolute() or root==Path("/") or root.resolve()!=root:raise ValueError("Configure an isolated promo directory")
    path=root/asset
    if (not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.mp4",asset) or path.is_symlink()
            or not path.is_file() or not 0<path.stat().st_size<=2000*1024**2):
        raise ValueError("Use an approved MP4 from the public promo directory")
    if platform=="shorts" and duration(path)>60:raise ValueError("Choose a short clip")
    return path


def request(url,token,data,method="POST",mime="application/json"):
    if not token:raise ValueError("Missing provider credential")
    headers={"Content-Type":mime,"Authorization":"Bearer "+token}
    if isinstance(data,dict):data=json.dumps(data).encode()
    else:headers["Content-Length"]=str(os.fstat(data.fileno()).st_size)
    req=urllib.request.Request(url,data=data,method=method,headers=headers)
    with gateway.request(req,timeout=600) as r:
        if "uploadType=resumable" in url:return r.headers.get("Location")
        return json.loads(r.read(1024*1024))


def publish(platform,item,env,send=request):
    from meta_marketing import graph,image_url
    text=item["caption"]
    if platform in ("telegram","main"):
        from telegram_vault import api
        target=env["CAMPAIGN_"+platform.upper()+"_CHANNEL"]
        if not re.fullmatch(r"@[a-zA-Z0-9_]{5,32}",target):raise ValueError("Public channel required")
        return api("sendMessage",chat_id=target,text=text)["message_id"]
    if platform=="x":
        if len(text)>260:raise ValueError("Caption too long")
        return send("https://api.x.com/2/tweets",env["X_USER_TOKEN"],{"text":text})["data"]["id"]
    if platform=="wordpress":
        host=env["WORDPRESS_HOST"]
        if not re.fullmatch(r"[a-zA-Z0-9.-]+",host):raise ValueError("Invalid WordPress host")
        import html
        return send("https://"+host+"/wp-json/wp/v2/posts",env["WORDPRESS_TOKEN"],
                    {"title":html.escape(item["title"]),"content":html.escape(text),"status":"publish"})["id"]
    if platform=="facebook":
        return graph(env["META_FB_PAGE_ID"],"feed",{"message":text},env["META_FB_PAGE_TOKEN"],env)
    if platform in ("instagram","pinterest"):
        image=image_url(item["asset"],env)
        if not image or urlsplit(image).query:raise ValueError("Choose a public JPEG")
        if platform=="pinterest":
            return send("https://api.pinterest.com/v5/pins",env["PINTEREST_TOKEN"],{
                "board_id":env["PINTEREST_BOARD"],"title":item["title"][:100],"description":text,
                "media_source":{"source_type":"image_url","url":image}})["id"]
        account,token=env["META_IG_ACCOUNT_ID"],env["META_IG_TOKEN"]
        container=graph(account,"media",{"image_url":image,"caption":text},token,env)
        return graph(account,"media_publish",{"creation_id":container},token,env)
    if platform not in ("youtube","shorts"):raise ValueError("Unknown channel")
    path=movie(item["asset"],platform)
    if gateway.digest(path)!=item["sha256"]:raise ValueError("Promo changed")
    token=env["YOUTUBE_OAUTH_TOKEN"]
    session=send("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        token,{"snippet":{"title":item["title"][:90],"description":text+(" #Shorts" if platform=="shorts" else "")},
               "status":{"privacyStatus":"private"}})
    u=urlsplit(session)
    if u.scheme!="https" or u.hostname not in ("www.googleapis.com","youtube.googleapis.com") or u.username or u.password:
        raise ValueError("Invalid YouTube upload destination")
    with path.open("rb") as f:return send(session,token,f,"PUT","video/mp4")["id"]


def ready(platform,env):
    keys={"telegram":"TELEGRAM_BOT_TOKEN CAMPAIGN_TELEGRAM_CHANNEL",
          "main":"TELEGRAM_BOT_TOKEN CAMPAIGN_MAIN_CHANNEL",
          "facebook":"META_GRAPH_VERSION META_FB_PAGE_ID META_FB_PAGE_TOKEN",
          "instagram":"META_GRAPH_VERSION META_IG_ACCOUNT_ID META_IG_TOKEN META_PUBLIC_ASSET_HOST",
          "x":"X_USER_TOKEN","wordpress":"WORDPRESS_HOST WORDPRESS_TOKEN",
          "youtube":"YOUTUBE_OAUTH_TOKEN PROMO_VIDEO_ROOT","shorts":"YOUTUBE_OAUTH_TOKEN PROMO_VIDEO_ROOT",
          "pinterest":"PINTEREST_BOARD PINTEREST_TOKEN META_PUBLIC_ASSET_HOST"}
    return platform in keys and all(env.get(k) for k in keys[platform].split())


def expiry_warnings(db, env, now):
    """Optional provider expiry metadata, never probe or log credentials."""
    expiry = json.loads(env.get("CAMPAIGN_EXPIRIES_JSON","{}"))
    if not isinstance(expiry,dict):
        raise ValueError("Invalid expiry policy")
    expired = set()
    with db:
        for name, end in expiry.items():
            if name not in PLATFORMS or type(end)!=int or not 0<end<2**40:
                raise ValueError("Invalid platform expiry")
            if end<=now+7*86400:
                event = ("expired" if end<=now else "expires within 7 days")+" · "+str(end)
                db.execute("INSERT OR IGNORE INTO dealer_notices(chat,event,created) VALUES(?,?,?)",
                           (name,event,now))
            if end<=now:
                expired.add(name)
    return expired


def tick(db,env=None,dispatch=publish,now=None):
    env=os.environ if env is None else env
    from telegram_panels import enabled
    if env.get("CAMPAIGNS_ENABLED")!="true" or not enabled(db,"marketing"):return
    now=int(time.time()) if now is None else now
    verified=set(env.get("CAMPAIGN_TESTED","").split(","))-expiry_warnings(db,env,now)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM campaigns WHERE state='queued' AND due<=? ORDER BY due LIMIT 1",(now,)).fetchone()
        if not row:return
        key=row["id"]
        data=json.loads(row["payload"])
        try:
            if row["platform"] not in verified or title(db,row["story"])!=data["title"]:raise ValueError()
            if data["episode"] is not None and not db.execute("""SELECT 1 FROM visible_audio WHERE story_id=? AND number=?
                UNION ALL SELECT 1 FROM visible_video WHERE story_id=? AND number=?""",(row["story"],data["episode"])*2).fetchone():
                raise ValueError()
        except ValueError:
            db.execute("UPDATE campaigns SET state='held' WHERE id=?",(key,))
            return
        # An empty credential must never trigger an outbound call.
        if dispatch is publish and not ready(row["platform"],env):
            db.execute("UPDATE campaigns SET state='held' WHERE id=?",(key,))
            return
        db.execute("UPDATE campaigns SET state='uncertain',attempts=attempts+1 WHERE id=?",(key,))
    try:
        remote=dispatch(row["platform"],data,env)
        if type(remote) not in (str,int) or not str(remote).strip() or remote==0:return
    except Exception:
        return
    with db:
        state="private" if row["platform"] in ("youtube","shorts") else "published"
        db.execute("UPDATE campaigns SET state=?,remote=? WHERE id=? AND state='uncertain'",(state,str(remote),key))


def reconcile(db,actor,key,action,evidence,views=None,clicks=None):
    owner(actor)
    if not isinstance(evidence,str) or not 1<=len(evidence.strip())<=240:raise ValueError("Provider evidence required")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT state,attempts FROM campaigns WHERE id=?",(key,)).fetchone()
        if not row:raise ValueError("Unknown campaign")
        state,attempts=row
        if action=="cancel" and state in ("queued","held"):
            db.execute("UPDATE campaigns SET state='cancelled' WHERE id=?",(key,))
        elif action=="retry" and state=="held" and attempts<3:
            db.execute("UPDATE campaigns SET state='queued',due=? WHERE id=?",(int(time.time())+60,key))
        elif action=="metrics" and state in ("published","private","confirmed") and all(type(v)==int and 0<=v<2**63 for v in (views,clicks)):
            db.execute("UPDATE campaigns SET views=?,clicks=?,measured=? WHERE id=?",(views,clicks,int(time.time()),key))
        elif action=="confirm" and state=="uncertain":
            db.execute("UPDATE campaigns SET state='confirmed',remote=? WHERE id=?",(evidence,key))
        else:raise ValueError("Invalid campaign transition")
        audit(db,actor,"campaign_"+action,key,evidence)
