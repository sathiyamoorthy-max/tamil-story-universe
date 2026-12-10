"""Server-only configuration for original/licensed story promotions."""
import argparse,os,secrets,time
from store import connect,init
from rewards import promo_digest,available
p=argparse.ArgumentParser()
s=p.add_subparsers(dest="cmd",required=True)
r=s.add_parser("reward");r.add_argument("story");r.add_argument("points",type=int);r.add_argument("days",type=int)
r=s.add_parser("promo");r.add_argument("story");r.add_argument("days",type=int);r.add_argument("uses",type=int);r.add_argument("valid_days",type=int)
a=p.parse_args()
with connect(os.getenv("STORY_DB","/data/store.db")) as db:
    init(db)
    if not available(db,a.story): raise SystemExit("Story must be licensed and have episodes")
    if not 1<=a.days<=365: raise SystemExit("Invalid access duration")
    if a.cmd=="reward":
        if not 1<=a.points<=1000000: raise SystemExit("Invalid points")
        db.execute("INSERT INTO reward_offers VALUES(?,?,?,1) ON CONFLICT(story_id) DO UPDATE SET points=excluded.points,days=excluded.days,enabled=1",(a.story,a.points,a.days))
        print("Reward configured")
    else:
        if not 1<=a.uses<=100000 or not 1<=a.valid_days<=365: raise SystemExit("Invalid limit")
        code=secrets.token_urlsafe(24)
        db.execute("INSERT INTO promo_codes VALUES(?,?,?,?,?,1)",(promo_digest(code),a.story,a.days,int(time.time())+a.valid_days*86400,a.uses))
        print("Share this code only with intended customers:",code)
