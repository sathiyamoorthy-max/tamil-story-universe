import gateway
"""Explicit owner correction from an authorized, already-owned private archive.
Never copies or deletes Telegram messages. Prior remote versions remain recoverable.
"""
import json,time
def init_versions(db):
    db.execute("""CREATE TABLE IF NOT EXISTS episode_versions(id INTEGER PRIMARY KEY,story_id TEXT NOT NULL,kind TEXT NOT NULL,number INTEGER NOT NULL,digest TEXT NOT NULL,file_id TEXT NOT NULL,file_unique TEXT NOT NULL,vault_chat TEXT NOT NULL,vault_message INTEGER NOT NULL,mime TEXT,fingerprint TEXT,reason TEXT NOT NULL,created INTEGER NOT NULL)""")
def list_versions(db,actor,sid,kind,number):
    from owner_controls import owner
    owner(actor)
    return [dict(r) for r in db.execute("SELECT id,digest,reason,created FROM episode_versions WHERE story_id=? AND kind=? AND number=? ORDER BY id DESC LIMIT 50",(sid,kind,number))]
def current(db,sid,kind,n):
    if kind=="audio":
        return db.execute("""SELECT e.digest,t.file_id,t.file_unique,t.vault_chat,t.vault_message,COALESCE(f.mime,'audio/mpeg') mime,a.digest fingerprint
        FROM episodes e JOIN telegram_audio t ON t.story_id=e.story_id AND t.number=e.number
        LEFT JOIN vault_audio_format f ON f.story_id=e.story_id AND f.number=e.number
        LEFT JOIN audio_fingerprints a ON a.story_id=e.story_id AND a.number=e.number
        WHERE e.story_id=? AND e.number=?""",(sid,n)).fetchone()
    return db.execute("SELECT digest,file_id,file_unique,vault_chat,vault_message,NULL mime,NULL fingerprint FROM video_assets WHERE story_id=? AND number=?",(sid,n)).fetchone()
def swap(db,actor,sid,kind,n,old,new,reason):
    from owner_controls import audit
    if old["digest"]==new["digest"]:raise ValueError("Identical media")
    if db.execute("""SELECT 1 FROM intake_copy_reservations WHERE kind=?
                     AND (digest=? OR file_unique=? OR fingerprint=?)""",
                  (kind,new["digest"],new["file_unique"],new["fingerprint"])).fetchone():
        raise ValueError("Replacement media is reserved by a pending vault copy")
    table="telegram_audio" if kind=="audio" else "video_assets"
    if db.execute("SELECT 1 FROM "+table+" WHERE file_unique=?",(new["file_unique"],)).fetchone():raise ValueError("File already indexed")
    if db.execute("SELECT 1 FROM "+("episodes" if kind=="audio" else "video_assets")+" WHERE digest=?",(new["digest"],)).fetchone():raise ValueError("Content already indexed")
    if kind=="audio" and new["fingerprint"] and db.execute("SELECT 1 FROM audio_fingerprints WHERE digest=? AND NOT(story_id=? AND number=?)",(new["fingerprint"],sid,n)).fetchone():raise ValueError("Audio already indexed")
    db.execute("INSERT INTO episode_versions(story_id,kind,number,digest,file_id,file_unique,vault_chat,vault_message,mime,fingerprint,reason,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(sid,kind,n,*(old[k] for k in ("digest","file_id","file_unique","vault_chat","vault_message","mime","fingerprint")),reason,int(time.time())))
    if kind=="audio":
        db.execute("UPDATE episodes SET digest=?,path=? WHERE story_id=? AND number=?",(new["digest"],"telegram:"+new["digest"],sid,n))
        db.execute("UPDATE telegram_audio SET file_id=?,file_unique=?,vault_chat=?,vault_message=? WHERE story_id=? AND number=?",(*(new[k] for k in ("file_id","file_unique","vault_chat","vault_message")),sid,n))
        db.execute("DELETE FROM audio_fingerprints WHERE story_id=? AND number=?",(sid,n))
        if new["fingerprint"]:db.execute("INSERT INTO audio_fingerprints VALUES(?,?,?)",(new["fingerprint"],sid,n))
        db.execute("INSERT INTO vault_audio_format VALUES(?,?,?) ON CONFLICT(story_id,number) DO UPDATE SET mime=excluded.mime",(sid,n,new["mime"]))
    else:
        db.execute("UPDATE video_assets SET digest=?,file_id=?,file_unique=?,vault_chat=?,vault_message=? WHERE story_id=? AND number=?",(*(new[k] for k in ("digest","file_id","file_unique","vault_chat","vault_message")),sid,n))
    audit(db,actor,"episode_version",sid,{"kind":kind,"number":n,"old":old["digest"],"new":new["digest"],"reason":reason})
def replace_from_queue(db,actor,sid,kind,n,chat,message,reason,download=None,probe=None):
    from owner_controls import owner
    from telegram_vault import config,story_routes,source_config,parse_source,fetch_audio,LIMIT
    from video_library import media_probe
    owner(actor)
    if kind not in ("audio","video") or type(n)!=int or not 1<=n<=1000000 or type(message)!=int or message<=0 or not isinstance(chat,str) or not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise ValueError("Invalid replacement")
    common,_=config()
    if not common or story_routes(common,db).get(sid)!=chat:raise ValueError("Use current verified dedicated archive only")
    if not db.execute("SELECT 1 FROM stories WHERE id=? AND licensed=1",(sid,)).fetchone():raise ValueError("Licensed series required")
    row=db.execute("SELECT i.*,k.kind FROM telegram_inbox i JOIN vault_media_kind k ON k.chat=i.chat AND k.message=i.message WHERE i.chat=? AND i.message=? AND i.state='review'",(chat,message)).fetchone()
    if not row or row["kind"]!=kind or row["size"]>gateway.limit():raise ValueError("Held media item unavailable")
    entry=source_config(chat,db)
    if not entry or parse_source(row["caption"],entry["aliases"],chat,common,db)!=(sid,n):raise ValueError("Caption does not match requested episode")
    old=current(db,sid,kind,n)
    if not old:raise ValueError("Existing Telegram episode required")
    sha,mime,fp=(probe or media_probe)((download or fetch_audio)(row["file_id"]),kind)
    new=dict(digest=sha,file_id=row["file_id"],file_unique=row["file_unique"],vault_chat=chat,vault_message=message,mime=mime,fingerprint=fp)
    with db:
        db.execute("BEGIN IMMEDIATE")
        latest=current(db,sid,kind,n)
        if not latest or latest["digest"]!=old["digest"] or story_routes(common,db).get(sid)!=chat or not db.execute("SELECT 1 FROM stories WHERE id=? AND licensed=1",(sid,)).fetchone():raise ValueError("Episode or mapping changed; reopen panel")
        if not db.execute("SELECT 1 FROM telegram_inbox WHERE chat=? AND message=? AND state='review'",(chat,message)).fetchone():raise ValueError("Queue item changed")
        swap(db,actor,sid,kind,n,latest,new,reason.strip())
        db.execute("UPDATE telegram_inbox SET state='stored',reason='Owner replacement' WHERE chat=? AND message=?",(chat,message))
def rollback(db,actor,sid,kind,n,version_id,reason,download=None):
    from owner_controls import owner
    from telegram_vault import config,fetch_audio
    from media_controls import historical_route
    import hashlib
    owner(actor)
    if kind not in ("audio","video") or type(n)!=int or type(version_id)!=int or not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise ValueError("Invalid restore")
    old=current(db,sid,kind,n)
    target=db.execute("SELECT * FROM episode_versions WHERE id=? AND story_id=? AND kind=? AND number=?",(version_id,sid,kind,n)).fetchone()
    common,_=config()
    if not old or not target or not common or not historical_route(db,sid,target["vault_chat"],common):raise ValueError("Version unavailable")
    data=(download or fetch_audio)(target["file_id"])
    if gateway.digest(data)!=target["digest"]:raise ValueError("Version checksum mismatch")
    with db:
        db.execute("BEGIN IMMEDIATE")
        latest=current(db,sid,kind,n)
        if not latest or latest["digest"]!=old["digest"] or not historical_route(db,sid,target["vault_chat"],common):raise ValueError("Current episode changed")
        swap(db,actor,sid,kind,n,latest,target,reason.strip())
