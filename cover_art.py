"""Small licensed public thumbnails only. Never expose a provider URL or original metadata."""
import hashlib
import io

from PIL import Image, ImageOps, UnidentifiedImageError
from owner_controls import owner, ensure, audit
from dealers import label


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS covers(
        sid TEXT PRIMARY KEY REFERENCES stories(id), jpeg BLOB NOT NULL,
        digest TEXT NOT NULL, rights TEXT NOT NULL)""")


def save(db, actor, sid, rights, raw):
    owner(actor)
    label(sid)
    label(rights,240)
    if not raw or len(raw)>1900*1024:
        raise ValueError("Choose a JPEG or PNG up to 1900 KiB")
    try:
        with Image.open(io.BytesIO(raw),formats=("JPEG","PNG")) as img:
            if img.width*img.height>8000000 or min(img.size)<96 or getattr(img,"is_animated",False):
                raise ValueError("Invalid cover dimensions")
            img.thumbnail((360,540))
            clean = ImageOps.exif_transpose(img).convert("RGB")
            out = io.BytesIO()
            clean.save(out,"JPEG",quality=78,optimize=True)
    except (OSError,UnidentifiedImageError,Image.DecompressionBombError,SyntaxError):
        raise ValueError("Cannot read cover") from None
    jpeg = out.getvalue()
    if len(jpeg)>128*1024:
        raise ValueError("Choose a simpler cover")
    digest = hashlib.sha256(jpeg).hexdigest()
    with db:
        db.execute("BEGIN IMMEDIATE")
        ensure(db,sid)
        db.execute("INSERT OR REPLACE INTO covers VALUES(?,?,?,?)",(sid,jpeg,digest,rights))
        audit(db,actor,"public_cover",sid,{"digest":digest})


def public(db,sid):
    return db.execute("""SELECT a.jpeg FROM covers a JOIN stories s ON s.id=a.sid
        LEFT JOIN story_controls c ON c.story_id=a.sid WHERE a.sid=? AND s.licensed=1
        AND COALESCE(c.archived,0)=0 AND COALESCE(c.playback,1)=1
        AND (EXISTS(SELECT 1 FROM visible_audio WHERE story_id=a.sid)
          OR EXISTS(SELECT 1 FROM visible_video WHERE story_id=a.sid))""",(sid,)).fetchone()
