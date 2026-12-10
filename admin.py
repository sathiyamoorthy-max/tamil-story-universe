"""Server-only operator controls. Never expose this CLI over HTTP."""
import os,argparse,json
from store import connect,init
from pathlib import Path
p=argparse.ArgumentParser()
sub=p.add_subparsers(dest="cmd",required=True)
sub.add_parser("stories");sub.add_parser("report")
lic=sub.add_parser("license");lic.add_argument("id");lic.add_argument("--evidence",required=True)
rev=sub.add_parser("revoke");rev.add_argument("id")
a=p.parse_args()
path=os.getenv("STORY_DB","data/store.db");Path(path).parent.mkdir(parents=True,exist_ok=True)
with connect(path) as db:
    init(db)
    db.execute("CREATE TABLE IF NOT EXISTS license_audit(story_id TEXT,evidence TEXT,recorded_at TEXT DEFAULT CURRENT_TIMESTAMP)")
    if a.cmd=="stories": print(json.dumps([dict(x) for x in db.execute("SELECT * FROM stories")],ensure_ascii=False,indent=2))
    elif a.cmd=="report":
        print(json.dumps(dict(db.execute("SELECT COUNT(*) paid_orders,COALESCE(SUM(stars),0) gross_stars FROM orders WHERE paid=1").fetchone())))
    elif a.cmd=="license":
        if not a.evidence.strip(): raise SystemExit("Rights evidence required")
        if not db.execute("UPDATE stories SET licensed=1 WHERE id=?",(a.id,)).rowcount: raise SystemExit("Unknown story")
        db.execute("INSERT INTO license_audit(story_id,evidence) VALUES(?,?)",(a.id,a.evidence))
    elif a.cmd=="revoke": db.execute("UPDATE stories SET licensed=0 WHERE id=?",(a.id,))
