"""Owner-managed series drafts, media visibility and verified dedicated vault routing."""
import uuid,re,unicodedata,time,json
def init_media(db):
    from episode_versions import init_versions
    init_versions(db)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS managed_publisher_sources(chat TEXT PRIMARY KEY,reference TEXT NOT NULL,aliases TEXT NOT NULL,enabled INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS series_rights(story_id TEXT PRIMARY KEY REFERENCES stories(id),reference TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS hidden_episodes(story_id TEXT REFERENCES stories(id),kind TEXT CHECK(kind IN ('audio','video')),number INTEGER,reason TEXT NOT NULL,PRIMARY KEY(story_id,kind,number));
    CREATE TABLE IF NOT EXISTS managed_vault_routes(story_id TEXT PRIMARY KEY REFERENCES stories(id),chat TEXT NOT NULL,rights_reference TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS retired_vault_routes(chat TEXT PRIMARY KEY,story_id TEXT NOT NULL REFERENCES stories(id));
    CREATE VIEW IF NOT EXISTS visible_audio AS SELECT e.* FROM episodes e WHERE NOT EXISTS(SELECT 1 FROM hidden_episodes h WHERE h.story_id=e.story_id AND h.kind='audio' AND h.number=e.number);
    CREATE VIEW IF NOT EXISTS visible_video AS SELECT e.* FROM video_assets e WHERE NOT EXISTS(SELECT 1 FROM hidden_episodes h WHERE h.story_id=e.story_id AND h.kind='video' AND h.number=e.number);
    """)
def create_series(db,actor,title,kind,reference):
    from owner_controls import owner,audit,ensure
    owner(actor)
    if not isinstance(title,str) or not 1<=len(title.strip())<=120 or any(ord(c)<32 for c in title):raise ValueError("Invalid title")
    title=unicodedata.normalize("NFKC",title.strip())
    if kind not in ("human","ai","original") or not isinstance(reference,str) or not 1<=len(reference.strip())<=240:raise ValueError("Content ownership or distribution rights reference required")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if any(unicodedata.normalize("NFKC",r[0]).casefold()==title.casefold() for r in db.execute("SELECT title FROM stories UNION SELECT alias FROM story_title_aliases")):raise ValueError("Title or alias already exists")
        sid=uuid.uuid4().hex
        db.execute("INSERT INTO stories(id,title,kind,plan,price,licensed) VALUES(?,?,?,'monthly',0,0)",(sid,title,kind))
        db.execute("INSERT INTO series_rights VALUES(?,?)",(sid,reference.strip()))
        ensure(db,sid)
        db.execute("UPDATE story_controls SET sales=0,managed_packages=1 WHERE story_id=?",(sid,))
        audit(db,actor,"create_series",sid,{"title":title,"kind":kind})
    return sid
def license_series(db,actor,sid,enabled):
    from owner_controls import owner,audit,ensure
    owner(actor)
    if type(enabled)!=bool:raise ValueError("Expected boolean")
    with db:
        db.execute("BEGIN IMMEDIATE");ensure(db,sid)
        if enabled and not db.execute("SELECT 1 FROM series_rights WHERE story_id=?",(sid,)).fetchone():raise ValueError("Rights record required")
        db.execute("UPDATE stories SET licensed=? WHERE id=?",(int(enabled),sid))
        audit(db,actor,"license_series",sid,enabled)
def visible(db,sid,kind,n):
    return not db.execute("SELECT 1 FROM hidden_episodes WHERE story_id=? AND kind=? AND number=?",(sid,kind,n)).fetchone()
def hide_episode(db,actor,sid,kind,n,hidden,reason):
    from owner_controls import owner,audit
    owner(actor)
    if kind not in ("audio","video") or type(n)!=int or not 1<=n<=1000000 or type(hidden)!=bool or not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise ValueError("Invalid episode or reason")
    table="episodes" if kind=="audio" else "video_assets"
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM "+table+" WHERE story_id=? AND number=?",(sid,n)).fetchone():raise ValueError("Episode not found")
        if hidden:db.execute("INSERT INTO hidden_episodes VALUES(?,?,?,?) ON CONFLICT(story_id,kind,number) DO UPDATE SET reason=excluded.reason",(sid,kind,n,reason.strip()))
        else:db.execute("DELETE FROM hidden_episodes WHERE story_id=? AND kind=? AND number=?",(sid,kind,n))
        audit(db,actor,"episode_visibility",sid,{"kind":kind,"number":n,"hidden":hidden,"reason":reason.strip()})
def inventory(db,actor,sid,kind,start,end):
    from owner_controls import owner
    owner(actor)
    if kind not in ("audio","video") or type(start)!=int or type(end)!=int or not 1<=start<=end<=1000000 or end-start>=100:raise ValueError("Choose up to 100 episodes")
    table="episodes" if kind=="audio" else "video_assets"
    rows={r[0]:r[1] for r in db.execute("SELECT e.number,h.reason FROM "+table+" e LEFT JOIN hidden_episodes h ON h.story_id=e.story_id AND h.number=e.number AND h.kind=? WHERE e.story_id=? AND e.number BETWEEN ? AND ?",(kind,sid,start,end))}
    return [{"number":n,"state":"missing" if n not in rows else "hidden" if rows[n] is not None else "available"} for n in range(start,end+1)]
def verify_private(chat,call):
    info=call("getChat",chat_id=chat)
    if str(info.get("id"))!=chat or info.get("type")!="channel" or info.get("username") or info.get("active_usernames"):raise ValueError("Private channel required")
    bot=call("getMe")
    member=call("getChatMember",chat_id=chat,user_id=bot["id"])
    if member.get("status")!="administrator" or member.get("can_post_messages") is not True:raise ValueError("Bot needs channel admin posting permission")
def set_route(db,actor,sid,chat,reference,call=None):
    from owner_controls import owner,audit,ensure
    from telegram_vault import config,story_routes,api,norm
    owner(actor)
    common,sources=config()
    if not common:raise ValueError("Configure common vault first")
    if not isinstance(chat,str) or (chat and not re.fullmatch(r"-100\d+",chat)) or chat==common:raise ValueError("Use dedicated private channel ID or empty to use common vault")
    if not isinstance(reference,str) or not 1<=len(reference.strip())<=240:raise ValueError("Ownership/rights reference required")
    from miniapp_mode import bot_only
    if chat or bot_only():verify_private(chat or common,call or api)
    with db:
        db.execute("BEGIN IMMEDIATE");ensure(db,sid)
        routes=story_routes(common,db)
        old=routes.get(sid)
        if chat:
            if db.execute("SELECT 1 FROM dealer_sources WHERE chat=?",(chat,)).fetchone():
                raise ValueError("Dealer sources cannot become private vaults")
            if any(s!=sid and c==chat for s,c in routes.items()):raise ValueError("Channel already assigned")
            if db.execute("SELECT 1 FROM retired_vault_routes WHERE chat=? AND story_id<>?",(chat,sid)).fetchone():raise ValueError("Channel belongs to another historical series")
            if any(db.execute("SELECT 1 FROM "+table+" WHERE vault_chat=? AND story_id<>?",(chat,sid)).fetchone() for table in ("telegram_audio","video_assets")):raise ValueError("Channel contains another series")
            entry=sources.get(chat,{})
            managed=db.execute("SELECT aliases FROM managed_publisher_sources WHERE chat=?",(chat,)).fetchone()
            if managed and any(v!=sid for v in json.loads(managed[0]).values()):raise ValueError("Shared managed publisher source cannot become a dedicated archive")
            if isinstance(entry,dict) and any(v!=sid for v in entry.get("aliases",{}).values()):raise ValueError("Shared publisher source cannot become a dedicated archive")
        if old and old!=chat:
            db.execute("INSERT OR IGNORE INTO retired_vault_routes VALUES(?,?)",(old,sid))
        db.execute("INSERT INTO managed_vault_routes VALUES(?,?,?) ON CONFLICT(story_id) DO UPDATE SET chat=excluded.chat,rights_reference=excluded.rights_reference",(sid,chat,reference.strip()))
        audit(db,actor,"vault_route",sid,{"from":old,"to":chat or common})
def historical_route(db,sid,chat,common):
    from telegram_vault import story_routes
    if chat==common or story_routes(common,db).get(sid)==chat:return True
    return bool(db.execute("SELECT 1 FROM retired_vault_routes WHERE chat=? AND story_id=?",(chat,sid)).fetchone())
def route_detail(db,actor,sid):
    from owner_controls import owner
    from telegram_vault import config,story_routes
    owner(actor)
    common,_=config()
    return {"enabled":bool(common),"active_channel":story_routes(common,db).get(sid,"") if common else "","historical_channels":[r[0] for r in db.execute("SELECT chat FROM retired_vault_routes WHERE story_id=?",(sid,))],"rights_record":bool(db.execute("SELECT 1 FROM series_rights WHERE story_id=?",(sid,)).fetchone())}

def set_source(db,actor,sid,chat,alias,reference,enabled,call=None):
    from owner_controls import owner,audit,ensure
    from telegram_vault import config,story_routes,source_config,norm,api
    owner(actor)
    common,_=config()
    if not common:raise ValueError("Vault disabled")
    if not isinstance(chat,str) or not re.fullmatch(r"-100\d{1,18}",chat) or not isinstance(alias,str) or not 1<=len(alias.strip())<=120 or not isinstance(reference,str) or not 1<=len(reference.strip())<=240 or type(enabled)!=bool:raise ValueError("Invalid source mapping")
    alias=alias.strip()
    if enabled:
        call=call or api
        try:
            info=call("getChat",chat_id=chat);me=call("getMe")
            member=call("getChatMember",chat_id=chat,user_id=me["id"])
        except Exception:raise ValueError("Cannot verify source channel membership") from None
        if str(info.get("id"))!=chat or info.get("type")!="channel" or member.get("status")!="administrator":raise ValueError("Authorized source channel and bot admin required")
    with db:
        db.execute("BEGIN IMMEDIATE");ensure(db,sid)
        if chat==common or chat in story_routes(common,db).values() or db.execute("SELECT 1 FROM retired_vault_routes WHERE chat=?",(chat,)).fetchone():raise ValueError("Use separate authorized publisher channel")
        current=source_config(chat,db)
        aliases=dict(current["aliases"]) if current else {}
        if any(norm(k)==norm(alias) and v!=sid for k,v in aliases.items()):raise ValueError("Alias belongs to another series")
        if enabled:aliases[alias]=sid
        else:aliases={k:v for k,v in aliases.items() if not (norm(k)==norm(alias) and v==sid)}
        db.execute("INSERT INTO managed_publisher_sources VALUES(?,?,?,?) ON CONFLICT(chat) DO UPDATE SET reference=excluded.reference,aliases=excluded.aliases,enabled=excluded.enabled",(chat,reference.strip(),json.dumps(aliases,ensure_ascii=False),int(bool(aliases))))
        audit(db,actor,"source_alias",sid,{"chat":chat,"alias":alias,"enabled":enabled})
def source_list(db,actor,sid):
    from owner_controls import owner
    from telegram_vault import config,source_config,story_routes
    owner(actor)
    common,env=config()
    if not common:return []
    chats=set(env)|{r[0] for r in db.execute("SELECT chat FROM managed_publisher_sources")}
    result=[]
    for chat in sorted(chats):
        if chat==common or chat in story_routes(common,db).values():continue
        current=source_config(chat,db)
        if current:
            result.extend({"chat":chat,"alias":k} for k,v in current["aliases"].items() if v==sid)
    return result
def review_queue(db,actor):
    from owner_controls import owner
    owner(actor)
    return [dict(r) for r in db.execute("SELECT chat,message,caption,state,reason FROM telegram_inbox WHERE state IN ('review','copying') ORDER BY rowid DESC LIMIT 100")]
