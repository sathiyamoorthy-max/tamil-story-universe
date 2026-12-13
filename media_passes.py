"""Format-specific and early-access passes using the existing order and grant ledgers."""
import secrets
import time
from business_controls import PLANS, MONTHLY_DAYS
from dealers import integer, label
from owner_controls import owner, audit, ensure

KINDS = ("audio", "video", "advance")


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS advance_windows(
      sid TEXT REFERENCES stories(id),kind TEXT,number INTEGER,opens INTEGER NOT NULL,
      PRIMARY KEY(sid,kind,number));
    CREATE TABLE IF NOT EXISTS media_scopes(
      scope TEXT PRIMARY KEY,sid TEXT NOT NULL REFERENCES stories(id),kind TEXT NOT NULL,
      UNIQUE(sid,kind));
    CREATE TABLE IF NOT EXISTS media_prices(
      scope TEXT REFERENCES media_scopes(scope),plan TEXT,rupees INTEGER,stars INTEGER,enabled INTEGER,
      PRIMARY KEY(scope,plan));
    CREATE TABLE IF NOT EXISTS media_quotes(
      order_id TEXT,channel TEXT,scope TEXT REFERENCES media_scopes(scope),plan TEXT,
      PRIMARY KEY(order_id,channel));
    CREATE TABLE IF NOT EXISTS courtesy_passes(
      id TEXT PRIMARY KEY,charge TEXT UNIQUE REFERENCES grants(charge));
    CREATE TABLE IF NOT EXISTS expenses(
      reference TEXT PRIMARY KEY,category TEXT,paise INTEGER,created INTEGER);
    """)


def window(db, actor, v):
    owner(actor)
    sid, kind = label(v.get("sid")), v.get("kind")
    number = integer(v.get("number"),1,1000000)
    opens = integer(v.get("opens"),1,32503680000)
    if kind not in ("audio","video"):
        raise ValueError("Invalid format")
    table = "episodes" if kind=="audio" else "video_assets"
    with db:
        db.execute("BEGIN IMMEDIATE")
        ensure(db,sid)
        args = (sid,kind,number)
        old = db.execute("SELECT opens FROM advance_windows WHERE sid=? AND kind=? AND number=?",args).fetchone()
        if (not old or opens>old[0]) and db.execute(
                f"SELECT 1 FROM {table} WHERE story_id=? AND number=?",(sid,number)).fetchone():
            raise ValueError("Cannot restrict a previously published episode")
        db.execute("INSERT OR REPLACE INTO advance_windows VALUES(?,?,?,?)",(*args,opens))
        audit(db,actor,"advance_window",sid,[kind,number,opens])


def early(db,sid,kind,n,now=None):
    now = int(time.time()) if now is None else now
    return bool(db.execute("SELECT 1 FROM advance_windows WHERE sid=? AND kind=? AND number=? AND opens>?",
                           (sid,kind,n,now)).fetchone())


def state(db,uid,sid,kind,number,now=None):
    from store import ENTITLED_STORIES
    now = int(time.time()) if now is None else now
    advance = early(db,sid,kind,number,now)
    # Legacy/all/combo grants keep regular rights. An advance pass includes both formats.
    total,timed,expiry = db.execute("""SELECT COUNT(*),COUNT(g.expires),MAX(g.expires) """
        + ENTITLED_STORIES + """ AND s.id=? AND
        (EXISTS(SELECT 1 FROM media_scopes m WHERE m.scope=g.story_id AND m.kind='advance')
         OR (?=0 AND NOT EXISTS(SELECT 1 FROM media_scopes m WHERE m.scope=g.story_id AND m.kind<>?)))""",
        (uid,now,sid,int(advance),kind)).fetchone()
    return dict(allowed=bool(total),expires_at=expiry if total and total==timed else None,server_now=now)


def scope_for(db,sid,kind):
    if kind=="regular":
        return sid
    if kind not in KINDS:
        raise ValueError("Invalid media scope")
    scope = "media:"+kind+":"+sid
    if db.execute("SELECT 1 FROM stories WHERE id=?",(scope,)).fetchone():
        raise ValueError("Reserved story ID")
    db.execute("INSERT OR IGNORE INTO media_scopes VALUES(?,?,?)",(scope,sid,kind))
    return scope


def price(db,actor,v):
    owner(actor)
    sid,kind,plan = label(v.get("sid")),v.get("kind"),v.get("plan")
    rupees = integer(v.get("rupees"),1,100000)
    stars = integer(v.get("stars"),1,100000)
    if kind not in KINDS or plan not in PLANS or type(v.get("enabled")) is not bool:
        raise ValueError("Invalid package")
    with db:
        db.execute("BEGIN IMMEDIATE")
        ensure(db,sid)
        scope = scope_for(db,sid,kind)
        db.execute("INSERT OR REPLACE INTO media_prices VALUES(?,?,?,?,?)",(scope,plan,rupees,stars,v["enabled"]))
        audit(db,actor,"media_price",sid,[kind,plan,rupees,stars,v["enabled"]])


def ready(db,sid,kind):
    now = int(time.time())
    for fmt in ("audio","video") if kind=="advance" else (kind,):
        table = {"audio":"visible_audio","video":"visible_video"}[fmt]
        if db.execute(f"""SELECT 1 FROM {table} a LEFT JOIN advance_windows w
                ON w.sid=a.story_id AND w.kind=? AND w.number=a.number
                WHERE a.story_id=? AND (?='advance' OR COALESCE(w.opens,0)<=?) LIMIT 1""",
                (fmt,sid,kind,now)).fetchone():
            return True
    return False


def quote(db,uid,sid,plan):
    if not isinstance(plan,str):
        raise ValueError("Missing offer")
    if plan in PLANS:
        row = db.execute("SELECT rupees,stars FROM series_packages WHERE story_id=? AND plan=? AND enabled=1",
                         (sid,plan)).fetchone()
        scope,period,kind = sid,plan,"regular"
    else:
        kind,_,period = plan.partition("-")
        if kind not in KINDS or period not in PLANS or not ready(db,sid,kind):
            raise ValueError("Unavailable media plan")
        scope = "media:"+kind+":"+sid
        row = db.execute("SELECT rupees,stars FROM media_prices WHERE scope=? AND plan=? AND enabled=1",
                         (scope,period)).fetchone()
    if not row:
        raise ValueError("Unavailable package")
    if db.execute("""SELECT 1 FROM grants g WHERE g.user_id=? AND g.revoked=0 AND g.expires IS NULL
        AND (g.story_id=? OR g.story_id=? OR (?<>'advance' AND (g.story_id IN (?, '*') OR EXISTS
              (SELECT 1 FROM combo_grant_items i WHERE i.charge=g.charge AND i.story_id=?))))""",
        (uid,scope,"media:advance:"+sid,kind,sid,sid)).fetchone():
        raise ValueError("Lifetime access already active")
    return scope,period,row[0],row[1]


def remember(db,order,channel,sid,scope,period):
    if scope!=sid:
        db.execute("INSERT INTO media_quotes VALUES(?,?,?,?)",(order,channel,scope,period))


def purchased(db,order,channel,sid):
    row = db.execute("""SELECT m.scope,m.sid,m.kind FROM media_quotes q JOIN media_scopes m USING(scope)
        WHERE order_id=? AND channel=?""",(order,channel)).fetchone()
    if row and (row["sid"]!=sid or not ready(db,sid,row["kind"])):
        raise ValueError("Media unavailable for approval")
    return row["scope"] if row else sid


def valid_checkout(db,order):
    row = db.execute("""SELECT m.sid,m.kind,q.plan,o.user_id,o.stars,o.days FROM media_quotes q
            JOIN media_scopes m USING(scope) JOIN orders o ON o.id=q.order_id
            WHERE q.order_id=? AND channel='stars'""",(order,)).fetchone()
    if not row:
        return None
    try:
        offer = quote(db,row["user_id"],row["sid"],row["kind"]+"-"+row["plan"])
        return offer[3]==row["stars"] and (row["days"] in MONTHLY_DAYS if row["plan"]=="monthly" else PLANS[row["plan"]]==row["days"])
    except ValueError:
        return False


def courtesy(db,actor,v):
    """Only explicit, idempotent owner gifts can be revoked here. Paid access uses refund review."""
    owner(actor)
    ref = label(v.get("reference"))
    with db:
        db.execute("BEGIN IMMEDIATE")
        if v.get("operation")=="revoke":
            from renewal_ledger import reconcile
            grant = db.execute("SELECT user_id,story_id FROM grants JOIN courtesy_passes USING(charge) WHERE id=?",(ref,)).fetchone()
            if not grant or not db.execute("""UPDATE grants SET revoked=1 WHERE revoked=0 AND charge=
                    (SELECT charge FROM courtesy_passes WHERE id=?)""",(ref,)).rowcount:
                raise ValueError("Unknown or revoked courtesy pass")
            reconcile(db,*grant)
        else:
            sid = label(v.get("sid"))
            uid = integer(v.get("user_id"),1,2**53-1)
            days = integer(v.get("days"),1,365)
            ensure(db,sid)
            scope = scope_for(db,sid,v.get("kind"))
            charge = "gift:"+secrets.token_hex(16)
            db.execute("INSERT INTO grants VALUES(?,?,?,?,0)",(uid,scope,int(time.time())+days*86400,charge))
            db.execute("INSERT INTO courtesy_passes VALUES(?,?)",(ref,charge))
        audit(db,actor,"courtesy_"+v["operation"],ref,{})


def expense(db,actor,v):
    owner(actor)
    ref = label(v.get("reference"))
    with db:
        db.execute("INSERT INTO expenses VALUES(?,?,?,?)",
                   (ref,label(v.get("category")),integer(v.get("paise"),1,100000000),int(time.time())))
        audit(db,actor,"expense",ref,{})


def directory(db,actor,before):
    owner(actor)
    integer(before,1,2**63-1)
    return [dict(r) for r in db.execute("""SELECT user_id,COUNT(*) grants_count,
            SUM(revoked=0 AND (expires IS NULL OR expires>?)) current_passes,
            MAX(CASE WHEN revoked=0 THEN expires END) last_expiry
            FROM grants WHERE user_id<? GROUP BY user_id ORDER BY user_id DESC LIMIT 50""",
            (int(time.time()),before))]
