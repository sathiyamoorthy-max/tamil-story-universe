"""Customer catalogue metadata and format-aware resume state."""
import time,unicodedata
from store import allowed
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
def metadata(db,sid,uid=None):
    from payment_review import packages
    from release_services import preview_list
    return {"previews":preview_list(db,sid,uid),"aliases":[r[0] for r in db.execute("SELECT alias FROM story_title_aliases WHERE story_id=?",(sid,))],"packages":packages(db,sid),**profile(db,sid)}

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
        if not allowed(db,uid,sid,now):raise PermissionError("Access unavailable")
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
        if key in seen or not allowed(db,uid,sid,now):continue
        table="visible_audio" if kind=="audio" else "visible_video"
        if not db.execute("SELECT 1 FROM "+table+" WHERE story_id=? AND number=?",(sid,ep)).fetchone():continue
        seen.add(key);item=dict(r)
        if item["completed"] and db.execute("SELECT 1 FROM "+table+" WHERE story_id=? AND number=?",(sid,ep+1)).fetchone():
            item.update(episode=ep+1,seconds=0,completed=0)
        out.append(item)
        if len(out)>=20:break
    return out
def next_episode(db,uid,sid,kind,number,now=None,direction=1):
    if kind not in ("audio","video") or type(number)!=int or not 1<=number<=1000000 or direction not in (-1,1):raise ValueError("Invalid episode")
    if not allowed(db,uid,sid,now):raise PermissionError("Access unavailable")
    table="visible_audio" if kind=="audio" else "visible_video"
    if not db.execute("SELECT 1 FROM "+table+" WHERE story_id=? AND number=?",(sid,number)).fetchone():raise LookupError("Episode unavailable")
    adjacent=number+direction
    found=db.execute("SELECT 1 FROM "+table+" WHERE story_id=? AND number=?",(sid,adjacent)).fetchone()
    return adjacent if found else None
