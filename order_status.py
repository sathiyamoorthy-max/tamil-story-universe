"""Customer-visible order tracking and staff exception queue. Read-only."""
import time
def customer_orders(db,uid,now=None):
    now=int(time.time()) if now is None else now
    rows=db.execute("""SELECT o.id,o.story_id,COALESCE(s.title,CASE WHEN o.story_id='*' THEN 'All Stories' ELSE 'Combo package' END) title,
      o.stars,o.days,o.paid,p.state review_state,p.admin_by,p.owner_by,p.received,g.expires,g.revoked,
      CASE WHEN g.charge IS NULL THEN 0 ELSE 1 END has_grant
      FROM orders o LEFT JOIN stories s ON s.id=o.story_id LEFT JOIN payment_review p ON p.order_id=o.id
      LEFT JOIN grants g ON g.charge=p.charge AND g.user_id=o.user_id
      LEFT JOIN checkout_claims c ON c.order_id=o.id
      LEFT JOIN miniapp_invoices i ON i.order_id=o.id
      WHERE o.user_id=? AND (p.order_id IS NOT NULL OR c.order_id IS NOT NULL OR o.paid=1 OR i.created>strftime('%s','now')-900)
      ORDER BY COALESCE(p.received,0) DESC,o.rowid DESC LIMIT 50""",(uid,)).fetchall()
    out=[]
    for r in rows:
        state=r["review_state"]
        if state=="refunded" or r["revoked"]: state="refunded_or_revoked"
        elif state=="held":state="held"
        elif state=="pending":state="awaiting_owner" if r["admin_by"] else "awaiting_admin"
        elif state=="active":state="active" if r["has_grant"] and (r["expires"] is None or r["expires"]>now) else "expired_or_unavailable"
        elif r["paid"]:state="historical_purchase"
        else:state="payment_unconfirmed"
        out.append(dict(order_id=r["id"],story_id=r["story_id"],title=r["title"],stars=r["stars"],days=30 if r["days"]==-1 else r["days"],state=state,expires_at=r["expires"] if state=="active" else None))
    return out
def exceptions(db,actor):
    from payment_review import role
    if not role(actor,db):raise ValueError("Staff only")
    return [dict(r) for r in db.execute("""SELECT o.id order_id,o.user_id,o.story_id,o.stars,
        COALESCE(p.state,'payment_unconfirmed') state,p.received,p.charge
        FROM orders o LEFT JOIN payment_review p ON p.order_id=o.id
        LEFT JOIN checkout_claims c ON c.order_id=o.id
        WHERE o.paid=0 AND (p.state='held' OR (c.order_id IS NOT NULL AND p.order_id IS NULL))
        ORDER BY o.rowid DESC LIMIT 100""")]
