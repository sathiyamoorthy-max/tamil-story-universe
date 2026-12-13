"""Opt-in official Meta publishing of rights-cleared public story promotions."""
import json,os,re,time,logging,urllib.request,urllib.parse
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
LOG=logging.getLogger(__name__)
def graph(account,edge,params,token,env):
    version=env.get("META_GRAPH_VERSION","")
    if not re.fullmatch(r"v[0-9]{1,3}\.0",version) or not str(account).isdigit() or edge not in ("feed","media","media_publish"):
        raise ValueError("Invalid Graph API configuration")
    req=urllib.request.Request("https://graph.facebook.com/"+version+"/"+str(account)+"/"+edge,data=urllib.parse.urlencode(params).encode(),headers={"Authorization":"Bearer "+token,"Content-Type":"application/x-www-form-urlencoded"})
    from gateway import request
    with request(req,timeout=30) as r:
        data=json.loads(r.read(200000))
    if data.get("error") or not str(data.get("id","")).strip(): raise ValueError("Graph API did not confirm result")
    return data["id"]
def caption(title):
    return "📚 "+title+"\nபுதிய அத்தியாயங்களை Tamil Story Universe-ல் கேளுங்கள்.\nஉங்கள் கதைகள், உங்கள் உலகம்.\n#TamilStories #TamilAudiobook #StoryUniverse"
def image_url(value,env):
    if not isinstance(value,str):return None
    try:u=urllib.parse.urlsplit(value)
    except ValueError:return None
    if u.scheme!="https" or u.hostname!=env.get("META_PUBLIC_ASSET_HOST") or u.username or u.password or u.fragment:return None
    if not u.path.lower().endswith((".jpg",".jpeg")):return None
    return value
def run(db,config,env=None,call=None,now=None):
    env=os.environ if env is None else env;call=graph if call is None else call
    if env.get("META_MARKETING_ENABLED")!="true":return []
    now=now or datetime.now(ZoneInfo("Asia/Kolkata"))
    if now.hour!=19:return []
    if not isinstance(config,list) or len(config)>10000:raise ValueError("Invalid marketing config")
    day=now.date().isoformat()
    db.execute("""CREATE TABLE IF NOT EXISTS meta_promotions(day TEXT,platform TEXT,story_id TEXT,state TEXT,remote_id TEXT,PRIMARY KEY(day,platform))""")
    choices=[]
    for x in config:
        if not isinstance(x,dict) or x.get("public_promotion_rights_confirmed") is not True:continue
        row=db.execute("SELECT id,title FROM stories s WHERE s.id=? AND s.licensed=1 AND EXISTS(SELECT 1 FROM episodes e WHERE e.story_id=s.id)",(x.get("story_id"),)).fetchone()
        if row: choices.append((row[0],row[1],image_url(x.get("image_url"),env)))
    if not choices:return []
    choices.sort()
    published=[]
    for platform,account,token in (("facebook",env.get("META_FB_PAGE_ID"),env.get("META_FB_PAGE_TOKEN")),("instagram",env.get("META_IG_ACCOUNT_ID"),env.get("META_IG_TOKEN"))):
        if not account or not token:continue
        pool=[x for x in choices if x[2]] if platform=="instagram" else choices
        if not pool:continue
        sid,title,url=pool[now.date().toordinal()%len(pool)]
        with db:
            claimed=db.execute("INSERT OR IGNORE INTO meta_promotions VALUES(?,?,?,'publishing',NULL)",(day,platform,sid)).rowcount
        if not claimed:continue
        try:
            if platform=="facebook":
                remote=call(account,"feed",{"message":caption(title)},token,env)
            else:
                container=call(account,"media",{"image_url":url,"caption":caption(title)},token,env)
                # Image container creation is normally synchronous. An unconfirmed publish is held for review.
                remote=call(account,"media_publish",{"creation_id":container},token,env)
            with db:db.execute("UPDATE meta_promotions SET state='published',remote_id=? WHERE day=? AND platform=?",(str(remote),day,platform))
            published.append(platform)
        except Exception:
            with db:db.execute("UPDATE meta_promotions SET state='uncertain' WHERE day=? AND platform=?",(day,platform))
            LOG.warning("Meta publication not confirmed: %s",platform)
    return published
def tick(db,root):
    if os.getenv("META_MARKETING_ENABLED")!="true":return
    p=Path(root)/"marketing.json"
    if not p.is_file() or p.is_symlink():return
    run(db,json.loads(p.read_text()))
