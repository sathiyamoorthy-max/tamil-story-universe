"""Refund-aware rolling pass ledger. Call within the caller's write transaction."""
def create_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS renewal_ledger(
        charge TEXT PRIMARY KEY REFERENCES grants(charge),user_id INTEGER NOT NULL,
        scope TEXT NOT NULL,approved_at INTEGER NOT NULL,duration_days INTEGER NOT NULL CHECK(duration_days IN (7,28,29,30,31,365)))""")
    db.execute("""CREATE TABLE IF NOT EXISTS renewal_dependencies(
        charge TEXT REFERENCES renewal_ledger(charge),predecessor TEXT REFERENCES grants(charge),
        PRIMARY KEY(charge,predecessor))""")
    db.execute("CREATE INDEX IF NOT EXISTS renewal_scope_idx ON renewal_ledger(user_id,scope)")

def init_ledger(db):
    # Keep insertion order and the dependency graph intact on existing installations.
    with db:
        db.execute("BEGIN IMMEDIATE")
        old=db.execute("SELECT sql FROM sqlite_master WHERE name='renewal_ledger'").fetchone()
        if old and "28,29,30,31" not in old[0]:
            create_tables(db)
            db.execute("ALTER TABLE renewal_dependencies RENAME TO legacy_dependencies")
            db.execute("ALTER TABLE renewal_ledger RENAME TO legacy_ledger")
            create_tables(db)
            db.execute("INSERT INTO renewal_ledger SELECT * FROM legacy_ledger ORDER BY rowid")
            db.execute("INSERT INTO renewal_dependencies SELECT * FROM legacy_dependencies")
            db.execute("DROP TABLE legacy_dependencies")
            db.execute("DROP TABLE legacy_ledger")
        create_tables(db)

def predecessors(db,uid,scope,now):
    return db.execute("""SELECT charge,expires FROM grants WHERE user_id=? AND story_id=?
        AND revoked=0 AND expires>? ORDER BY expires,charge""",(uid,scope,now)).fetchall()

def add(db,charge,uid,scope,approved_at,days,previous):
    db.execute("INSERT INTO renewal_ledger VALUES(?,?,?,?,?)",(charge,uid,scope,approved_at,days))
    db.executemany("INSERT INTO renewal_dependencies VALUES(?,?)",((charge,r[0]) for r in previous))

def reconcile(db,uid,scope):
    # Insertion order is dependency order; every predecessor existed before the new grant.
    rows=db.execute("""SELECT l.charge,l.approved_at,l.duration_days
        FROM renewal_ledger l JOIN grants g ON g.charge=l.charge
        WHERE l.user_id=? AND l.scope=? AND g.revoked=0 ORDER BY l.rowid""",(uid,scope)).fetchall()
    for charge,approved,days in rows:
        prev=db.execute("""SELECT MAX(g.expires) FROM renewal_dependencies d
            JOIN grants g ON g.charge=d.predecessor
            WHERE d.charge=? AND g.user_id=? AND g.story_id=? AND g.revoked=0""",(charge,uid,scope)).fetchone()[0]
        expiry=max(approved,prev or approved)+days*86400
        db.execute("UPDATE grants SET expires=? WHERE charge=? AND user_id=? AND revoked=0",(expiry,charge,uid))
