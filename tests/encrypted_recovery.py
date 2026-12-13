"""Rehearse a database-only export with one disposable encryption identity, no network."""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import staging
import store

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    os.environ["GNUPGHOME"]=tmp
    dbpath=root/"snapshot.db"
    with closing(store.connect(dbpath)) as db:
        store.init(db)
        with db:
            sid=db.execute("SELECT id FROM stories LIMIT 1").fetchone()[0]
            db.execute("INSERT INTO grants VALUES(1,?,NULL,'fixture-receipt',0)",(sid,))
            db.execute("INSERT INTO orders VALUES('original',1,?,50,0,1)",(sid,))
            db.execute("INSERT INTO episodes VALUES(?,1,'digest','telegram:digest')",(sid,))
            db.execute("INSERT INTO telegram_audio VALUES(?,1,'test','unique','-1001',9)",(sid,))
        db.execute("PRAGMA journal_mode=DELETE")
    checksum=hashlib.sha256(dbpath.read_bytes()).hexdigest()
    dbpath.with_suffix(".sha256").write_text(checksum)
    cmd=["gpg","--no-options","--batch","--no-auto-key-locate","--no-auto-key-retrieve"]
    try:
        subprocess.run(cmd+["--pinentry-mode","loopback","--passphrase","","--quick-generate-key",
                       "recovery fixture <test@invalid.example>","rsa2048","encr","1d"],check=True)
        keys=subprocess.check_output(cmd+["--with-colons","--list-keys"],text=True)
        recipient=next(line.split(":")[9] for line in keys.splitlines() if line.startswith("fpr:"))
        encrypted=staging.encrypt_snapshot(dbpath,recipient)
        assert encrypted.stat().st_mode & 0o077==0
        assert b"fixture-receipt" not in encrypted.read_bytes()
        other=root/"restore.db"
        subprocess.run(cmd+["--output",str(other),"--decrypt",str(encrypted)],check=True)
        assert hashlib.sha256(other.read_bytes()).hexdigest()==checksum
        staging.verify_db(other)
        with closing(store.connect(other)) as db:
            store.init(db)
            assert db.execute("SELECT charge FROM grants").fetchone()[0]=="fixture-receipt"
            assert db.execute("SELECT paid FROM orders").fetchone()[0]==1
            assert db.execute("SELECT vault_message FROM telegram_audio").fetchone()[0]==9
        dbpath.with_suffix(".sha256").write_text("incorrect")
        try:
            staging.encrypt_snapshot(dbpath,recipient)
            raise AssertionError("Accepted incorrect checksum")
        except ValueError:
            pass
    finally:
        subprocess.run(["gpgconf","--kill","gpg-agent"],check=True)
    print("PASS disposable GnuPG export, decrypt, integrity, migration, grants, order and storage references")
