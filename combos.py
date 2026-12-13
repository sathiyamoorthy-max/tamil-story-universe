"""Fixed-membership combo purchases, using server-configured Stars prices."""
from business_controls import duration as term_days
import re,uuid
from rewards import available
from business_controls import PLANS
def create_order(db,uid,key,offer,monthly_days):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}",key): raise ValueError("Invalid combo")
    if not isinstance(offer,dict): raise ValueError("Offer unavailable")
    ids=offer.get("stories");stars=offer.get("stars");plan=offer.get("plan")
    if not isinstance(ids,list) or not 2<=len(ids)<=50 or any(not isinstance(x,str) for x in ids) or len(set(ids))!=len(ids): raise ValueError("Invalid combo stories")
    if type(stars)!=int or not 1<=stars<=100000 or plan not in tuple(PLANS): raise ValueError("Invalid combo price")
    order=uuid.uuid4().hex
    # Scope incorporates membership so renewal cannot extend a different combo.
    import hashlib
    scope="combo:"+key+":"+hashlib.sha256("\0".join(sorted(ids)).encode()).hexdigest()[:24]
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not all(available(db,s) for s in ids): raise ValueError("One or more stories unavailable")
        db.execute("INSERT INTO orders VALUES(?,?,?,?,?,0)",(order,uid,scope,stars,term_days(db,plan)))
        db.executemany("INSERT INTO combo_order_items VALUES(?,?)",((order,s) for s in ids))
    return order,stars,plan
def checkout_ready(db,order):
    rows=db.execute("SELECT story_id FROM combo_order_items WHERE order_id=?",(order,)).fetchall()
    return bool(rows) and all(available(db,r[0]) for r in rows)
