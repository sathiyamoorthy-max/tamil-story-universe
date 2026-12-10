"""Operator-reviewed noncash referral loyalty credit; never a cash payout."""
import time
def credit(db,invited,charge,points,now=None):
    now=int(time.time()) if now is None else now
    if type(points)!=int or not 1<=points<=10000: raise ValueError("Invalid points")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("""SELECT r.referrer FROM referrals r JOIN grants g ON g.user_id=r.invited_user
            WHERE r.invited_user=? AND g.charge=? AND g.revoked=0
            AND g.charge NOT LIKE 'reward:%' AND g.charge NOT LIKE 'promo:%'
            AND EXISTS(SELECT 1 FROM orders o WHERE o.user_id=g.user_id AND o.story_id=g.story_id AND o.paid=1 AND o.stars>0)""",(invited,charge)).fetchone()
        if not row: raise ValueError("No qualifying verified purchase")
        if db.execute("SELECT 1 FROM referral_credits WHERE invited_user=? OR charge=?",(invited,charge)).fetchone(): raise ValueError("Already credited")
        db.execute("INSERT INTO referral_credits VALUES(?,?,?,?,?)",(invited,row[0],charge,points,now))
        return row[0]
if __name__=="__main__":
    import argparse,os
    from store import connect,init
    parser=argparse.ArgumentParser()
    parser.add_argument("invited",type=int);parser.add_argument("verified_charge");parser.add_argument("points",type=int)
    parser.add_argument("--reviewed-payment-and-referral",action="store_true",required=True)
    a=parser.parse_args()
    with connect(os.getenv("STORY_DB","/data/store.db")) as db:
        init(db);print("Credited loyalty points to:",credit(db,a.invited,a.verified_charge,a.points))
