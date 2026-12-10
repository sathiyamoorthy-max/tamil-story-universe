"""Local features with no third-party account or model dependency."""
from datetime import datetime
from zoneinfo import ZoneInfo

def month_end(now):
    """Exclusive midnight at the start of next calendar month in India."""
    dt=datetime.fromtimestamp(now,ZoneInfo("Asia/Kolkata"))
    year=dt.year+(dt.month==12)
    month=1 if dt.month==12 else dt.month+1
    return int(datetime(year,month,1,tzinfo=dt.tzinfo).timestamp())

def recommendations(db,user):
    # Explicitly content-based; never infer sensitive preferences.
    return [dict(r) for r in db.execute("""
        SELECT s.id,s.title,s.genre,s.kind
        FROM stories s
        WHERE s.licensed=1 AND (EXISTS(SELECT 1 FROM visible_audio e WHERE e.story_id=s.id) OR EXISTS(SELECT 1 FROM visible_video v WHERE v.story_id=s.id))
          AND NOT EXISTS(SELECT 1 FROM story_controls c WHERE c.story_id=s.id AND (c.archived=1 OR c.playback=0))
          AND NOT EXISTS(SELECT 1 FROM progress p WHERE p.user_id=? AND p.story_id=s.id)
          AND NOT EXISTS(SELECT 1 FROM playback_history h WHERE h.user_id=? AND h.story_id=s.id)
        ORDER BY CASE WHEN s.genre IS NOT NULL AND s.genre IN
          (SELECT f.genre FROM favourites v JOIN stories f ON f.id=v.story_id WHERE v.user_id=?) THEN 0 ELSE 1 END,
          s.title LIMIT 12
    """,(user,user,user))]

def support_answer(topic):
    return {
        "payment":"Payments use Telegram Stars. For a missing purchase or refund, contact @toonworldvsm2 with the order reference, never your OTP or password.",
        "access":"Open My Library. A single-story pass unlocks only its purchased story. Monthly access expires as shown in your order.",
        "audio":"If an episode is incorrect or cannot play, report its story name and episode number to @toonworldvsm2.",
        "privacy":"Audio is streamed with account checks. Never share your account or login details."
    }.get(topic,"Contact @toonworldvsm2 for support.")
