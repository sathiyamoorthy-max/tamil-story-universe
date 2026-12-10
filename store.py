"""Persistent store and entitlement rules. SQLite WAL, UTC timestamps."""
import sqlite3, time, json, hashlib
from pathlib import Path

def connect(path):
    db=sqlite3.connect(path,timeout=15)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db

def init(db):
    db.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS stories(id TEXT PRIMARY KEY,title TEXT NOT NULL,kind TEXT NOT NULL,plan TEXT NOT NULL,price INTEGER NOT NULL,licensed INTEGER NOT NULL DEFAULT 0,author TEXT,studio TEXT,genre TEXT);
    CREATE TABLE IF NOT EXISTS episodes(story_id TEXT REFERENCES stories(id),number INTEGER CHECK(number>0),digest TEXT UNIQUE NOT NULL,path TEXT NOT NULL,PRIMARY KEY(story_id,number));
    CREATE TABLE IF NOT EXISTS grants(user_id INTEGER,story_id TEXT,expires INTEGER,charge TEXT UNIQUE NOT NULL,revoked INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,user_id INTEGER,story_id TEXT,stars INTEGER,days INTEGER,paid INTEGER DEFAULT 0);
    """)
    for s in json.loads(Path(__file__).with_name("catalogue.json").read_text())["stories"]:
        sid=hashlib.sha256(s["title"].casefold().encode()).hexdigest()[:20]
        db.execute("INSERT OR IGNORE INTO stories(id,title,kind,plan,price) VALUES(?,?,?,?,?)",(sid,s["title"],s["type"],s["plan"],s["price"]))
    db.commit()

def allowed(db,user,story,now=None):
    now=int(time.time()) if now is None else now
    return bool(db.execute("""SELECT 1 FROM stories s JOIN grants g ON (g.story_id=s.id OR g.story_id='*')
        WHERE s.id=? AND s.licensed=1 AND g.user_id=? AND g.revoked=0 AND (g.expires IS NULL OR g.expires>?)""",(story,user,now)).fetchone())

def settle(db,order,user,stars,charge,now=None):
    now=int(time.time()) if now is None else now
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM orders WHERE id=? AND user_id=? AND stars=?",(order,user,stars)).fetchone()
        if not row: return False
        if row["paid"]:
            return bool(db.execute("SELECT 1 FROM grants WHERE charge=? AND user_id=? AND story_id=?",(charge,user,row["story_id"])).fetchone())
        if db.execute("SELECT 1 FROM grants WHERE charge=?",(charge,)).fetchone(): return False
        expiry=None
        if row["days"]:
            prev=db.execute("SELECT MAX(expires) FROM grants WHERE user_id=? AND story_id=? AND revoked=0",(user,row["story_id"])).fetchone()[0]
            expiry=max(now,prev or now)+row["days"]*86400
        db.execute("INSERT INTO grants(user_id,story_id,expires,charge) VALUES(?,?,?,?)",(user,row["story_id"],expiry,charge))
        db.execute("UPDATE orders SET paid=1 WHERE id=?",(order,))
        return True
