"""Effective playback entitlement, including overlapping and lifetime passes."""
import time
from contextlib import closing
def access_state(db,uid,sid,now=None):
    now=int(time.time()) if now is None else now
    from store import ENTITLED_STORIES
    row=db.execute("""SELECT COUNT(*),COUNT(g.expires),MAX(g.expires) """
                   +ENTITLED_STORIES+" AND s.id=?",(uid,now,sid)).fetchone()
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
