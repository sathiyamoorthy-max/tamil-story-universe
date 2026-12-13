"""Customer catalogue metadata and format-aware resume state."""
import time,unicodedata
from collections import defaultdict
from store import access_expiries
import media_passes
from rewards import eligible_trials
def init_customer(db):
    db.execute("""CREATE TABLE IF NOT EXISTS playback_history(user_id INTEGER NOT NULL,story_id TEXT REFERENCES stories(id),kind TEXT CHECK(kind IN ('audio','video')),episode INTEGER NOT NULL,seconds INTEGER NOT NULL,completed INTEGER NOT NULL,updated INTEGER NOT NULL,PRIMARY KEY(user_id,story_id,kind,episode))""")
    db.execute("""CREATE TABLE IF NOT EXISTS story_profiles(
        story_id TEXT PRIMARY KEY REFERENCES stories(id),
        status TEXT NOT NULL CHECK(status IN ('unknown','ongoing','completed')),
        description TEXT NOT NULL
    )""")
def fold(s):
    return " ".join(unicodedata.normalize("NFKC",str(s or "")).casefold().split())
def matches(query,*fields):
    return all(any(token in fold(field) for field in fields) for token in fold(query).split())
def catalogue(db,uid,checkout):
    unlocked=access_expiries(db,uid)
    trials=eligible_trials(db,uid)
    blocked={r[0] for r in db.execute("SELECT story_id FROM story_user_blocks WHERE user_id=?",(uid,))}
    aliases=defaultdict(list)
    for sid,alias in db.execute("SELECT story_id,alias FROM story_title_aliases"):
        aliases[sid].append(alias)
    packages=defaultdict(list)
    for sid,plan,rupees,stars in db.execute("""
        SELECT p.story_id,p.plan,p.rupees,p.stars FROM series_packages p
        LEFT JOIN story_controls c USING(story_id)
        WHERE p.enabled=1 AND COALESCE(c.archived,0)=0 AND COALESCE(c.sales,1)=1
          AND COALESCE(c.playback,1)=1 ORDER BY p.plan
    """):
        packages[sid].append({"plan":plan,"rupees":rupees,"stars":stars})
    for r in db.execute("""SELECT m.sid,m.kind,p.plan,p.rupees,p.stars FROM media_prices p
            JOIN media_scopes m USING(scope) LEFT JOIN story_controls c ON c.story_id=m.sid
            WHERE p.enabled=1 AND COALESCE(c.archived,0)=0 AND COALESCE(c.sales,1)=1
            AND COALESCE(c.playback,1)=1"""):
        if media_passes.ready(db,r["sid"],r["kind"]):
            plan=r["kind"]+"-"+r["plan"]
            try:media_passes.quote(db,uid,r["sid"],plan)
            except ValueError:continue
            packages[r["sid"]].append(dict(plan=plan,rupees=r["rupees"],stars=r["stars"]))
    previews=defaultdict(list)
    for sid,kind,number in db.execute("""
        SELECT p.story_id,p.kind,p.number FROM free_previews p
        JOIN stories s ON s.id=p.story_id LEFT JOIN story_controls c ON c.story_id=s.id
        WHERE s.licensed=1 AND COALESCE(c.archived,0)=0 AND COALESCE(c.playback,1)=1
          AND NOT EXISTS(SELECT 1 FROM story_user_blocks b WHERE b.story_id=s.id AND b.user_id=?)
          AND ((p.kind='audio' AND EXISTS(
               SELECT 1 FROM visible_audio a WHERE a.story_id=s.id AND a.number=p.number))
            OR (p.kind='video' AND EXISTS(
               SELECT 1 FROM visible_video v WHERE v.story_id=s.id AND v.number=p.number)))
    """,(uid,)):
        if media_passes.early(db,sid,kind,number):continue
        previews[sid].append({"kind":kind,"number":number})
    rows=db.execute("""
        SELECT s.id,s.title,EXISTS(SELECT 1 FROM covers cv WHERE cv.sid=s.id) AS cover,s.kind,s.plan,s.price,s.licensed,s.author,s.studio,s.genre,
            COALESCE((SELECT MAX(e.created) FROM episode_events e WHERE e.story_id=s.id),0) AS latest,
            COALESCE(c.archived,0) AS archived, COALESCE(p.status,'unknown') AS status,
            COALESCE(p.description,d.description,'') AS description,
            (SELECT COUNT(*) FROM visible_audio a WHERE a.story_id=s.id) AS audio_count,
            (SELECT COUNT(*) FROM visible_video v WHERE v.story_id=s.id) AS video_count
        FROM stories s LEFT JOIN story_controls c ON c.story_id=s.id
        LEFT JOIN story_profiles p ON p.story_id=s.id
        LEFT JOIN genre_candidates d ON d.story_id=s.id ORDER BY s.title
    """)
    result=[]
    for row in rows:
        sid=row["id"]
        has_access=sid in unlocked
        if not row["archived"] or has_access:
            result.append(dict(row,unlocked=has_access,checkout_enabled=checkout,
                               expires_at=unlocked.get(sid),trial_days=trials.get(sid) if not has_access else None,
                               aliases=aliases[sid],previews=previews[sid],
                               packages=[] if sid in blocked else eligible_packages(db,uid,sid,packages[sid],has_access and unlocked[sid] is None)))
    return result

def eligible_packages(db,uid,sid,offers,lifetime):
    if not lifetime:return offers
    result=[]
    for offer in offers:
        try:media_passes.quote(db,uid,sid,offer["plan"])
        except ValueError:continue
        result.append(offer)
    return result

def profile(db,sid):
    row=db.execute("SELECT status,description FROM story_profiles WHERE story_id=?",(sid,)).fetchone()
    if row:return dict(row)
    fallback=db.execute("SELECT description FROM genre_candidates WHERE story_id=?",(sid,)).fetchone()
    return {"status":"unknown","description":fallback[0] if fallback else ""}
def save(db,uid,sid,kind,episode,seconds,completed=False,now=None):
    if kind not in ("audio","video") or not isinstance(sid,str) or type(episode)!=int or not 1<=episode<=1000000 or type(seconds)!=int or not 0<=seconds<=86400 or type(completed)!=bool:raise ValueError("Invalid progress")
    now=int(time.time()) if now is None else now
    table="visible_audio" if kind=="audio" else "visible_video"
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not media_passes.state(db,uid,sid,kind,episode,now)["allowed"]:raise PermissionError("Access unavailable")
        if not db.execute("SELECT 1 FROM "+table+" WHERE story_id=? AND number=?",(sid,episode)).fetchone():raise LookupError("Episode unavailable")
        db.execute("INSERT INTO playback_history VALUES(?,?,?,?,?,?,?) ON CONFLICT(user_id,story_id,kind,episode) DO UPDATE SET seconds=excluded.seconds,completed=excluded.completed,updated=excluded.updated",(uid,sid,kind,episode,seconds,int(completed),now))
        if kind=="audio":db.execute("INSERT INTO progress VALUES(?,?,?,?,?) ON CONFLICT(user_id,story_id,episode) DO UPDATE SET seconds=excluded.seconds,updated=excluded.updated",(uid,sid,episode,seconds,now))
def recent(db,uid,now=None):
    rows=db.execute("""SELECT story_id,kind,episode,seconds,completed,updated FROM playback_history WHERE user_id=?
      UNION ALL SELECT p.story_id,'audio',p.episode,p.seconds,0,p.updated FROM progress p WHERE p.user_id=? AND NOT EXISTS(SELECT 1 FROM playback_history h WHERE h.user_id=p.user_id AND h.story_id=p.story_id AND h.kind='audio' AND h.episode=p.episode)
      ORDER BY updated DESC LIMIT 200""",(uid,uid)).fetchall()
    out=[];seen=set()
    for r in rows:
        sid,kind,ep=r[0:3];key=(sid,kind)
        if key in seen or not media_passes.state(db,uid,sid,kind,ep,now)["allowed"]:continue
        table="visible_audio" if kind=="audio" else "visible_video"
        if not db.execute("SELECT 1 FROM "+table+" WHERE story_id=? AND number=?",(sid,ep)).fetchone():continue
        seen.add(key);item=dict(r)
        if item["completed"] and media_passes.state(db,uid,sid,kind,ep+1,now)["allowed"] and db.execute("SELECT 1 FROM "+table+" WHERE story_id=? AND number=?",(sid,ep+1)).fetchone():
            item.update(episode=ep+1,seconds=0,completed=0)
        out.append(item)
        if len(out)>=20:break
    return out
def next_episode(db,uid,sid,kind,number,now=None,direction=1):
    if kind not in ("audio","video") or type(number)!=int or not 1<=number<=1000000 or direction not in (-1,1):raise ValueError("Invalid episode")
    if not media_passes.state(db,uid,sid,kind,number,now)["allowed"]:raise PermissionError("Access unavailable")
    table="visible_audio" if kind=="audio" else "visible_video"
    if not db.execute("SELECT 1 FROM "+table+" WHERE story_id=? AND number=?",(sid,number)).fetchone():raise LookupError("Episode unavailable")
    adjacent=number+direction
    found=db.execute("SELECT 1 FROM "+table+" WHERE story_id=? AND number=?",(sid,adjacent)).fetchone()
    return adjacent if found and media_passes.state(db,uid,sid,kind,adjacent,now)["allowed"] else None
