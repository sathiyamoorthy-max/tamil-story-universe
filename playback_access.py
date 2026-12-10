"""Effective playback entitlement, including overlapping and lifetime passes."""
import time
from contextlib import closing
def access_state(db,uid,sid,now=None):
    now=int(time.time()) if now is None else now
    from owner_controls import playback_open
    if not playback_open(db,uid,sid):return {"allowed":False,"expires_at":None,"server_now":now}
    row=db.execute("""SELECT COUNT(*) total,COUNT(g.expires) timed,MAX(g.expires) expiry
        FROM stories s JOIN grants g ON (g.story_id=s.id OR g.story_id='*' OR EXISTS(
          SELECT 1 FROM combo_grant_items i WHERE i.charge=g.charge AND i.story_id=s.id))
        WHERE s.id=? AND s.licensed=1 AND g.user_id=? AND g.revoked=0
        AND (g.expires IS NULL OR g.expires>?)""",(sid,uid,now)).fetchone()
    total,timed,expiry=row
    return {"allowed":bool(total),"expires_at":expiry if total and timed==total else None,"server_now":now}

def guarded_stream(source,check,deadline=None,clock=time.time,interval=1):
    """Stop sending further chunks when access ends; cannot recall transmitted bytes."""
    next_check=0
    try:
        for chunk in source:
            now=clock()
            if deadline is not None and now>=deadline:return
            if now>=next_check:
                if not check():return
                next_check=now+interval
            yield chunk
    finally:
        close=getattr(source,"close",None)
        if close:close()
