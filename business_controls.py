"""Owner-controlled staff permissions and global offers, persisted in SQLite."""
import os,json,re,hashlib
PLANS={"weekly":7,"monthly":30,"yearly":365,"lifetime":0}
MONTHLY_DAYS=(28,29,30,31)
DURATIONS=(0,7,*MONTHLY_DAYS,365)


def duration(db,plan):
    if plan!="monthly":return PLANS[plan]
    row=db.execute("SELECT value FROM owner_settings WHERE key='monthly_days'").fetchone()
    days=int(row[0]) if row else 30
    if days not in MONTHLY_DAYS:raise ValueError("Invalid monthly term")
    return days


def set_monthly(db,actor,days):
    from owner_controls import owner,audit
    owner(actor)
    if type(days)!=int or days not in MONTHLY_DAYS:raise ValueError("Use 28–31 days")
    with db:
        db.execute("INSERT OR REPLACE INTO owner_settings VALUES('monthly_days',?)",(str(days),))
        audit(db,actor,"new_monthly_terms","monthly",{"days":days})


PERMISSIONS=("review","pricing","reports")
def init_business(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS staff_permissions(user_id INTEGER PRIMARY KEY,review INTEGER NOT NULL,pricing INTEGER NOT NULL,reports INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS global_offers(kind TEXT NOT NULL,key TEXT NOT NULL,plan TEXT NOT NULL,stars INTEGER NOT NULL,stories TEXT NOT NULL,enabled INTEGER NOT NULL,PRIMARY KEY(kind,key));
    """)
def bootstrap():
    raw=os.getenv("OWNER_TELEGRAM_ID") or os.getenv("ADMIN_TELEGRAM_ID","")
    owner=int(raw) if raw.isdigit() and int(raw)>0 else None
    admins={int(x.strip()) for x in os.getenv("PAYMENT_ADMIN_IDS","").split(",") if x.strip().isdigit() and int(x.strip())>0}-{owner}
    return owner,admins
def staff_map(db=None):
    owner,admins=bootstrap()
    result={uid:{"review":True,"pricing":True,"reports":str(uid)==os.getenv("ADMIN_TELEGRAM_ID","")} for uid in admins}
    if db is not None:
        for r in db.execute("SELECT user_id,review,pricing,reports FROM staff_permissions"):
            if r[0]!=owner:result[r[0]]={p:bool(r[i+1]) for i,p in enumerate(PERMISSIONS)}
    return result
def can(db,uid,permission):
    owner,_=bootstrap()
    if type(uid)!=int or uid<=0 or permission not in PERMISSIONS:return False
    return uid==owner or bool(staff_map(db).get(uid,{}).get(permission))
def set_staff(db,actor,uid,permissions):
    from owner_controls import audit
    owner,_=bootstrap()
    if owner is None or actor!=owner:raise ValueError("Owner only")
    if type(uid)!=int or not 0<uid<2**52 or uid==owner or not isinstance(permissions,dict) or set(permissions)!=set(PERMISSIONS) or any(type(x)!=bool for x in permissions.values()):raise ValueError("Invalid staff permissions")
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO staff_permissions VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET review=excluded.review,pricing=excluded.pricing,reports=excluded.reports",(uid,*(int(permissions[p]) for p in PERMISSIONS)))
        if not permissions["pricing"]:
            db.execute("DELETE FROM price_proposals WHERE proposer=?",(uid,))
        if not permissions["review"]:
            db.execute("UPDATE payment_review SET admin_by=NULL,owner_by=NULL WHERE state='pending' AND admin_by=?",(uid,))
            db.execute("UPDATE web_orders SET admin=NULL,state='pending' WHERE state='verified' AND admin=?",(uid,))
            db.execute("UPDATE web_orders SET admin=NULL,state='submitted' WHERE state='bank_checked' AND admin=?",(uid,))
            db.execute("DELETE FROM upi_views WHERE actor=?",(uid,))
        audit(db,actor,"staff_permissions",str(uid),permissions)
def staff_list(db,actor):
    if actor!=bootstrap()[0] or actor is None:raise ValueError("Owner only")
    return [{"user_id":uid,**p} for uid,p in sorted(staff_map(db).items())]
def offers(db,kind):
    if kind not in ("all","combo"):raise ValueError("Invalid kind")
    raw=json.loads(os.getenv("ALL_PLAN_STARS_JSON" if kind=="all" else "COMBO_OFFERS_JSON","{}"))
    result={}
    if isinstance(raw,dict):
        for key,v in raw.items():
            if kind=="all" and key in PLANS and type(v)==int and 1<=v<=100000:result[key]={"plan":key,"stars":v,"stories":[],"enabled":True}
            elif kind=="combo" and isinstance(v,dict) and v.get("plan") in PLANS and type(v.get("stars"))==int and 1<=v["stars"]<=100000 and isinstance(v.get("stories"),list):result[key]={**v,"enabled":True}
    for r in db.execute("SELECT key,plan,stars,stories,enabled FROM global_offers WHERE kind=?",(kind,)):
        result[r[0]]={"plan":r[1],"stars":r[2],"stories":json.loads(r[3]),"enabled":bool(r[4])}
    return result
def set_offer(db,actor,kind,key,plan,stars,stories,enabled):
    from owner_controls import audit
    if actor!=bootstrap()[0] or actor is None:raise ValueError("Owner only")
    if kind not in ("all","combo") or not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}",key) or plan not in PLANS or type(stars)!=int or not 1<=stars<=100000 or type(enabled)!=bool or not isinstance(stories,list):raise ValueError("Invalid offer")
    if kind=="all" and (key!=plan or stories):raise ValueError("All-story key must equal plan")
    if kind=="combo":
        if not 2<=len(stories)<=50 or any(not isinstance(s,str) for s in stories) or len(set(stories))!=len(stories):raise ValueError("Choose 2–50 unique series")
        if any(not db.execute("SELECT 1 FROM stories WHERE id=?",(s,)).fetchone() for s in stories):raise ValueError("Unknown series")
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO global_offers VALUES(?,?,?,?,?,?) ON CONFLICT(kind,key) DO UPDATE SET plan=excluded.plan,stars=excluded.stars,stories=excluded.stories,enabled=excluded.enabled",(kind,key,plan,stars,json.dumps(stories),int(enabled)))
        audit(db,actor,"global_offer",kind+":"+key,{"plan":plan,"stars":stars,"stories":stories,"enabled":enabled})
def checkout_valid(db,order):
    row=db.execute("SELECT id,story_id,stars,days FROM orders WHERE id=?",(order,)).fetchone()
    if not row:return False
    scope=row[1];days=30 if row[3]==-1 else row[3]
    if scope=="*":
        plan="monthly" if days in MONTHLY_DAYS else next((p for p,d in PLANS.items() if d==days),None)
        if not db.execute("SELECT 1 FROM global_offers WHERE kind='all' AND key=?",(plan,)).fetchone():return True
        o=offers(db,"all").get(plan)
        return bool(o and o["enabled"] and o["stars"]==row[2])
    if scope.startswith("combo:"):
        parts=scope.split(":")
        if len(parts)!=3:return False
        key=parts[1]
        if not db.execute("SELECT 1 FROM global_offers WHERE kind='combo' AND key=?",(key,)).fetchone():return True
        o=offers(db,"combo").get(key)
        ids=[x[0] for x in db.execute("SELECT story_id FROM combo_order_items WHERE order_id=?",(order,))]
        return bool(o and o["enabled"] and o["stars"]==row[2] and (days in MONTHLY_DAYS if o["plan"]=="monthly" else PLANS[o["plan"]]==days) and sorted(o["stories"])==sorted(ids))
    return True
def audit_rows(db,actor):
    if actor!=bootstrap()[0] or actor is None:raise ValueError("Owner only")
    return [dict(r) for r in db.execute("SELECT actor,action,scope,detail,created FROM owner_audit ORDER BY id DESC LIMIT 100")]
