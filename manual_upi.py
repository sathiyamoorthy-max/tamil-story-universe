"""Website-only INR orders. Evidence is a claim until two people match bank credit."""
import hashlib
from io import BytesIO
import os
import re
import sqlite3
import time
from urllib.parse import quote, urlencode

import qrcode
from PIL import Image, ImageOps

import owner_controls as controls
import payment_review as review
import renewal_ledger
import webshop

MAX_BYTES = 2 * 1024 * 1024
PAY_WINDOW = 30 * 60
PROOF_WINDOW = 24 * 3600
RETENTION = 30 * 86400
REASONS = ("unclear", "no_credit", "wrong_amount", "reference_mismatch", "duplicate")


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS upi_orders(
        id TEXT PRIMARY KEY REFERENCES web_orders(id), vpa TEXT NOT NULL, payee TEXT NOT NULL,
        utr TEXT UNIQUE, digest TEXT UNIQUE, submitted INTEGER, reason TEXT,
        updated INTEGER NOT NULL, refund_reference TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS upi_images(
        id TEXT PRIMARY KEY REFERENCES upi_orders(id), jpeg BLOB NOT NULL);
    CREATE TABLE IF NOT EXISTS upi_views(
        id TEXT REFERENCES upi_orders(id), actor INTEGER, digest TEXT NOT NULL,
        PRIMARY KEY(id,actor));
    CREATE INDEX IF NOT EXISTS web_orders_state_time ON web_orders(state,created);
    """)


def payee(env):
    vpa = env.get("UPI_PAYEE_VPA", "").strip()
    name = env.get("UPI_PAYEE_NAME", "").strip()
    if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{1,99}@[a-zA-Z0-9]{2,64}", vpa)
            or not 2 <= len(name) <= 70 or not name.isprintable()):
        return None
    return vpa, name


def configured(env):
    return (env.get("MANUAL_UPI_ENABLED") == "true" and env.get("MANUAL_UPI_TESTED") == "true"
            and bool(payee(env)))


def enabled(db):
    return controls.payments_open(db, configured(os.environ)) and review.configured(db)


def maintain(db, now=None):
    now = int(time.time()) if now is None else now
    with db:
        db.execute("""UPDATE web_orders SET state='expired'
            WHERE state='awaiting_proof' AND created<=?""", (now - PROOF_WINDOW,))
        db.execute("""UPDATE web_orders SET state='held' WHERE state='needs_proof'
            AND id IN (SELECT id FROM upi_orders WHERE updated<=?)""", (now - PROOF_WINDOW,))
        db.execute("""DELETE FROM upi_images WHERE id IN (
            SELECT id FROM upi_orders JOIN web_orders USING(id)
            WHERE state IN ('active','refunded','rejected') AND updated<=?)""", (now - RETENTION,))


def create(db, uid, sid, plan, rupees):
    now = int(time.time())
    maintain(db, now)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not enabled(db) or review.role(uid, db):
            raise ValueError("Checkout unavailable")
        key = webshop.reserve(db, uid, sid, plan, rupees, now, "awaiting_proof")
        db.execute("INSERT INTO upi_orders(id,vpa,payee,updated) VALUES(?,?,?,?)",
                   (key, *payee(os.environ), now))
        controls.audit(db, uid, "upi_order", key, {"paise": rupees * 100})
    return {"id": key}


def lookup(db, key):
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("Invalid order")
    row = db.execute("""SELECT w.*,u.vpa,u.payee,u.utr,u.digest,u.reason,u.submitted,u.updated
        FROM web_orders w JOIN upi_orders u USING(id) WHERE w.id=?""", (key,)).fetchone()
    if not row:
        raise ValueError("Unknown order")
    return row


def can_pay(db, row, now):
    return (row["state"] == "awaiting_proof" and now < row["created"] + PAY_WINDOW
            and enabled(db) and payee(os.environ) == (row["vpa"], row["payee"])
            and webshop.active(db, row["user_id"], row["story"]))


def uri(row):
    amount = row["amount"]
    return "upi://pay?" + urlencode({
        "pa": row["vpa"], "pn": row["payee"], "tr": row["id"], "tn": "TSU " + row["id"],
        "am": f"{amount // 100}.{amount % 100:02d}", "cu": "INR"
    }, quote_via=quote)


def qr(db, uid, key):
    row = lookup(db, key)
    if row["user_id"] != uid or not can_pay(db, row, int(time.time())):
        raise ValueError("Order unavailable")
    out = BytesIO()
    qrcode.make(uri(row), box_size=6, border=4).save(out, format="PNG")
    return out.getvalue()


def customer_orders(db, uid):
    now = int(time.time())
    rows = db.execute("""SELECT w.id,w.story,s.title,w.state,w.amount,w.days,w.created,
        u.vpa,u.payee,u.reason,u.utr,u.updated,w.user_id
        FROM web_orders w LEFT JOIN upi_orders u USING(id) LEFT JOIN stories s ON s.id=w.story
        WHERE w.user_id=? ORDER BY w.created DESC,w.rowid DESC LIMIT 50""", (uid,))
    for row in rows:
        item = {k: row[k] for k in ("id","story","title","state","amount","days","created","reason")}
        item["method"] = "upi" if row["vpa"] else "hosted"
        if row["vpa"]:
            item["utr_tail"] = row["utr"][-4:] if row["utr"] else None
            item["pay_until"] = row["created"] + PAY_WINDOW
            item["submit_until"] = proof_deadline(row)
            if row["state"] == "awaiting_proof" and now >= item["submit_until"]:
                item["state"] = "expired"
            if row["state"] == "needs_proof" and now >= item["submit_until"]:
                item["state"] = "held"
            if can_pay(db, row, now):
                item.update(vpa=row["vpa"], payee=row["payee"])
        yield item


def clean_image(data):
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Invalid image size")
    try:
        with Image.open(BytesIO(data), formats=("PNG","JPEG")) as source:
            if (source.width * source.height > 8_000_000 or max(source.size) > 5000
                    or min(source.size) < 120 or getattr(source, "is_animated", False)):
                raise ValueError("Invalid dimensions")
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1800, 2200))
            image.info.clear()
            out = BytesIO()
            image.save(out, "JPEG", quality=88)
    except (Image.DecompressionBombError, OSError, SyntaxError, TypeError) as error:
        raise ValueError("Invalid screenshot") from error
    if out.tell() > MAX_BYTES:
        raise ValueError("Image too large")
    return out.getvalue()


def valid_utr(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9]{12}", value) and value != "000000000000"


def proof_deadline(row):
    return (row["updated"] if row["state"] == "needs_proof" else row["created"]) + PROOF_WINDOW


def submit(db, uid, key, utr, data):
    def check():
        row = lookup(db, key)
        if (row["user_id"] != uid or row["state"] not in ("awaiting_proof","needs_proof")
                or int(time.time()) >= proof_deadline(row) or not valid_utr(utr)):
            raise ValueError("Invalid submission")
    check()
    jpeg = clean_image(data)
    digest = hashlib.sha256(jpeg).hexdigest()
    now = int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        check()
        try:
            db.execute("UPDATE upi_orders SET utr=?,digest=?,submitted=?,updated=?,reason=NULL WHERE id=?",
                       (utr, digest, now, now, key))
        except sqlite3.IntegrityError as error:
            raise ValueError("Duplicate evidence") from error
        db.execute("INSERT OR REPLACE INTO upi_images VALUES(?,?)", (key, jpeg))
        db.execute("DELETE FROM upi_views WHERE id=?", (key,))
        db.execute("UPDATE web_orders SET state='submitted' WHERE id=?", (key,))
        controls.audit(db, uid, "upi_submitted", key, {})
    return {"state": "submitted"}


def view(db, actor, key):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = lookup(db, key)
        if (not review.role(actor, db) or actor == row["user_id"]
                or row["state"] not in ("submitted", "bank_checked", "held")):
            raise ValueError("Proof unavailable")
        image = db.execute("SELECT jpeg FROM upi_images WHERE id=?", (key,)).fetchone()
        if not image or hashlib.sha256(image[0]).hexdigest() != row["digest"]:
            raise ValueError("Proof unavailable")
        db.execute("INSERT OR REPLACE INTO upi_views VALUES(?,?,?)", (key, actor, row["digest"]))
        controls.audit(db, actor, "upi_proof_view", key, {})
        return image[0]


def check_credit(db, row, actor, data):
    viewed = db.execute("SELECT 1 FROM upi_views WHERE id=? AND actor=? AND digest=?",
                        (row["id"], actor, row["digest"])).fetchone()
    if (not viewed or data.get("confirmed") is not True or type(data.get("paise")) is not int
            or data["paise"] != row["amount"] or data.get("utr") != row["utr"]
            or not valid_utr(row["utr"]) or data.get("reference") != row["id"]
            or not enabled(db) or not webshop.active(db, row["user_id"], row["story"])):
        raise ValueError("Check the bank credit, order and screenshot")


def decide(db, actor, key, data):
    now = int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = lookup(db, key)
        role = review.role(actor, db)
        if not role or actor == row["user_id"]:
            raise ValueError("Independent reviewer required")
        op, state = data.get("operation"), row["state"]
        reason, detail = None, {}
        if op == "verify" and role == "admin" and state == "submitted":
            check_credit(db, row, actor, data)
            state = "bank_checked"
            db.execute("UPDATE web_orders SET admin=? WHERE id=?", (actor, key))
        elif op == "approve" and role == "owner" and state == "bank_checked":
            if review.role(row["admin"], db) != "admin" or row["admin"] in (actor, row["user_id"]):
                raise ValueError("New independent review required")
            check_credit(db, row, actor, data)
            webshop.activate(db, row, "upi:" + key, now)
            state = "active"
            detail = {"admin": row["admin"], "paise": row["amount"]}
        elif op == "request_proof" and role == "owner" and state in ("held","submitted","bank_checked","expired"):
            reason = data.get("reason")
            if reason not in ("unclear", "reference_mismatch"):
                raise ValueError("Choose a correction reason")
            state = "needs_proof"
            detail["reason"] = reason
            db.execute("UPDATE web_orders SET admin=NULL WHERE id=?", (key,))
            db.execute("DELETE FROM upi_views WHERE id=?", (key,))
        elif op in ("hold","reject") and state in ("submitted","bank_checked","held"):
            reason = data.get("reason")
            if reason not in REASONS or (op == "reject" and role != "owner"):
                raise ValueError("Decision or reason unavailable")
            state = "held" if op == "hold" else "rejected"
            detail["reason"] = reason
            db.execute("UPDATE web_orders SET admin=NULL WHERE id=?", (key,))
            db.execute("DELETE FROM upi_views WHERE id=?", (key,))
        elif op == "reopen" and state == "held" and role == "owner":
            state = "submitted"
        elif op == "refund" and state == "active" and role == "owner":
            reference = data.get("refund_reference")
            if (not valid_utr(reference) or reference == row["utr"] or data.get("confirmed") is not True
                    or data.get("reference") != key or type(data.get("paise")) is not int or data["paise"] != row["amount"]):
                raise ValueError("Confirm the full bank refund")
            db.execute("UPDATE upi_orders SET refund_reference=? WHERE id=?", (reference, key))
            db.execute("UPDATE grants SET revoked=1 WHERE charge=?", ("upi:" + key,))
            scope=db.execute("SELECT story_id FROM grants WHERE charge=?",("upi:"+key,)).fetchone()[0]
            renewal_ledger.reconcile(db, row["user_id"], scope)
            state = "refunded"
        else:
            raise ValueError("Review sequence invalid")
        db.execute("UPDATE web_orders SET state=? WHERE id=?", (state, key))
        db.execute("UPDATE upi_orders SET reason=?,updated=? WHERE id=?", (reason, now, key))
        controls.audit(db, actor, "upi_" + state, key, detail)
        return {"state": state}


def queue(db, actor, page, group):
    role = review.role(actor, db)
    groups = {"review": ("submitted","bank_checked","held","needs_proof"), "active": ("active",),
              "closed": ("rejected","refunded","expired")}
    if not role or group not in groups or not 0 <= page <= 100000:
        raise ValueError("Invalid queue")
    states = groups[group]
    placeholders = ",".join("?" for _ in states)
    rows = db.execute(f"""SELECT w.id,w.story,s.title,w.user_id,w.days,w.amount,w.state,w.admin,
        w.created,u.submitted,u.reason,u.utr,u.vpa,u.payee
        FROM upi_orders u JOIN web_orders w USING(id) JOIN stories s ON s.id=w.story
        WHERE w.state IN ({placeholders}) AND w.user_id<>?
        ORDER BY u.updated DESC,w.id LIMIT 26 OFFSET ?""", (*states, actor, page * 25)).fetchall()
    orders = []
    for row in rows[:25]:
        item = dict(row)
        if group != "review" or row["state"] == "needs_proof":
            item["utr"] = "…" + row["utr"][-4:] if row["utr"] else None
        orders.append(item)
    return {"role": role, "more": len(rows) > 25, "orders": orders}


def summary(db, now, start):
    counts = dict(db.execute("""SELECT state,count(*) FROM web_orders JOIN upi_orders USING(id)
        WHERE state IN ('submitted','bank_checked','held','needs_proof') GROUP BY state"""))
    totals = db.execute("""SELECT COUNT(*) orders, COALESCE(SUM(amount),0) paise
        FROM web_orders JOIN upi_orders USING(id) WHERE state='active' AND activated>=?""", (start,)).fetchone()
    overdue = db.execute("""SELECT COUNT(*) FROM web_orders JOIN upi_orders USING(id)
        WHERE state IN ('submitted','bank_checked','held') AND submitted<=?""", (now - 86400,)).fetchone()[0]
    return dict(enabled=enabled(db), submitted=counts.get("submitted",0), verified=counts.get("bank_checked",0),
                held=counts.get("held",0), corrections=counts.get("needs_proof",0), overdue=overdue, orders=totals[0], inr=totals[1]/100)
