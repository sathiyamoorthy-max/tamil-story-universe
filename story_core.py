"""Initial domain rules for Tamil Story Universe."""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib

@dataclass(frozen=True)
class Entitlement:
    user_id: int
    story_id: str | None
    expires_at: datetime | None
    revoked: bool = False

def can_listen(user_id, story_id, grants, licensed=False, now=None):
    if not licensed:
        return False
    now = now or datetime.now(timezone.utc)
    return any(g.user_id == user_id and not g.revoked
               and (g.story_id is None or g.story_id == story_id)
               and (g.expires_at is None or g.expires_at > now)
               for g in grants)

def verify_episode(*, expected_story, source_story, expected_number,
                   source_number, audio, trusted_digest, authorized):
    """Fail closed against a trusted, independently supplied manifest."""
    return (authorized and bool(audio) and expected_number > 0
            and expected_story == source_story
            and expected_number == source_number
            and bool(trusted_digest)
            and hashlib.sha256(audio).hexdigest() == trusted_digest)
