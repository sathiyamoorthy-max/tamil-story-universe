"""Read-only reference monitoring. Never imports, installs or checks out upstream code."""
import base64
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import subprocess
import time
import urllib.request
import urllib.error

import gateway
from owner_controls import owner, audit
from source_trust import verify_manifest

BASE = {
    "Bot-copy-": {
        "sha": "1f2feee304ed7c6b01a8f6d48b903cf73880bd3f",
        "entry": "bot.py",
        "build": "d72be97f59f68eb6ea4d9d7eea8248d690fcf9900b88f5607461e01bc2e641fa",
        "files": {
            ".gitignore": "21cf553ec56e32811b2b867405ad726b44b5db3c",
            "bot.py": "76e58e3598e6f91a6d544de66b140cc6a64473bb",
            "requirements.txt": "21a17f629a82d68609bc4e2d49dfed134b8ba34e"
        }
    },
    "my-saver-bot": {
        "sha": "39283f1a6440d2835e36f477977c720cf8f497a4",
        "entry": "main.py",
        "build": "f90aa2efadaaab728bed2da524f3301f656a5966d9bec9ce6c98ca7b6debf3e8",
        "files": {
            "main.py": "6dc1e6e7eddc9e04529e6fd266c720c7bbff474c",
            "requirements.txt": "b95fb5f2a6c3a9c18d01b8a2b127e98bb4871ba1",
            "runtime.txt": "5fa6f4127ac8611d65cb4e5604309bdb0f6b430b"
        }
    },
    "Save-recricted-pro": {
        "sha": "ff9b5bd9e32684e710cb423982f846236031d5da",
        "entry": "bot.py",
        "build": "ec56da696fe6fbdb08867922a18d6050fe7f2e35d893c35b6c6fe12bd80ca78f",
        "files": {
            ".github/workflows/ci.yml": "ff58951a2b78a9aff058035768f94673fdbdf105",
            ".gitignore": "4b63850254054352634e8da9ba3a064c4ecfdeb1",
            "Dockerfile": "15b96a868476b218e5dbe06baa1d434f81c12531",
            "README.md": "9baa9d384975e949e28423c69ee2d7315e56ad2f",
            "SHA256SUMS.txt": "7bde819a33cc5abcbe07966e921eebc82788d6b9",
            "bot.py": "a62a83cc04937449940fadec286ce73dc58aea1b",
            "env.example": "07950268d704e52b38753cc7e14d6a01af4469b6",
            "requirements.txt": "9bae6b0e3b6192bbb0a6f841b8a3c1aa841682f8",
            "session_generator.py": "1ef151cf393cd5362408409eeea1a078dd8250b4"
        }
    }
}
SHA = re.compile("[0-9a-f]{40}")
LIMIT = 1024*1024
ADAPTER_VERSION = "2"


def local_contract():
    # No upstream code, paths, content, private credentials or production database.
    probe=Path(__file__).resolve().with_name("catalogue_adapters.py")
    try:
        run=subprocess.run([sys.executable,"-I","-B","-S",str(probe),"--check-contract"],
                           env={},cwd="/",stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL,timeout=5,check=True)
        return run.stdout==b"verified\n"
    except (OSError,subprocess.SubprocessError):
        return False


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS reference_heads(
      repo TEXT PRIMARY KEY, accepted TEXT, previous TEXT, observed TEXT, build TEXT,
      checked INTEGER DEFAULT 0, due INTEGER DEFAULT 0, failures INTEGER DEFAULT 0,
      status TEXT DEFAULT 'baseline');
    CREATE TABLE IF NOT EXISTS reference_checks(
      repo TEXT, sha TEXT, adapter TEXT, revision TEXT, outcome TEXT, checked INTEGER,
      PRIMARY KEY(repo,sha,adapter,revision));
    CREATE TABLE IF NOT EXISTS reference_candidates(
      repo TEXT, sha TEXT, build TEXT, flags TEXT, summary TEXT, state TEXT, created INTEGER,
      PRIMARY KEY(repo,sha));
    """)
    with db:
        db.executemany("""INSERT OR IGNORE INTO reference_heads(repo,accepted,observed,build)
            VALUES(?,?,?,?)""", ((name,v["sha"],v["sha"],v["build"]) for name,v in BASE.items()))


def fetch(repo, path):
    # Allowlisted repository and internally generated SHA paths only.
    if repo not in BASE:
        raise ValueError("Unknown reference")
    headers = {"Accept":"application/vnd.github+json","User-Agent":"TSU-reference-monitor"}
    if repo == "Save-recricted-pro":
        headers["Authorization"] = "Bearer "+os.environ["UPSTREAM_PRIVATE_READ_TOKEN"]
    req = urllib.request.Request("https://api.github.com/repos/sathiyamoorthy-max/"+repo+"/"+path,headers=headers)
    with gateway.request(req,timeout=8) as resp:
        data = resp.read(LIMIT+1)
    if len(data)>LIMIT:
        raise ValueError("Reference exceeds review limit")
    return json.loads(data)


def sha(value):
    if not isinstance(value,str) or not SHA.fullmatch(value):
        raise ValueError("Invalid Git object")
    return value


def inspect(repo, head, read):
    baseline = BASE[repo]
    tree = read(repo,"git/trees/"+sha(head["commit"]["tree"]["sha"])+"?recursive=1")
    if tree["truncated"] or len(tree["tree"])>1000:
        raise ValueError("Review incomplete tree")
    files = {}
    flags = set()
    for f in tree["tree"]:
        if f["type"]=="tree":
            continue
        if f.get("mode") not in ("100644","100755") or f["type"]!="blob":
            flags.add("special-file")
        files[f["path"]] = sha(f["sha"])
    changed = {path for path in set(files)|set(baseline["files"])
               if files.get(path)!=baseline["files"].get(path)}
    for path in changed:
        p = path.lower()
        if any(k in p for k in ("requirements","lock","pyproject","setup.","runtime","pipfile")):
            flags.add("dependencies")
        elif any(k in p for k in ("migration","schema",".sql","database")):
            flags.add("migration")
        elif any(k in p for k in ("permission","auth","session","token","secret","env",".github","docker")):
            flags.add("permissions")
        elif p.startswith(("license","copying")):
            flags.add("licence")
        elif p not in ("readme.md","changelog.md"):
            flags.add("code-or-unknown")
    if not any(p.lower().startswith(("license","copying")) for p in files):
        flags.add("reuse-unverified")
    entry = baseline["entry"]
    if entry not in files:
        flags.add("entry-removed")
        build = ""
    elif files[entry]==baseline["files"][entry]:
        build = baseline["build"]
    else:
        blob = read(repo,"git/blobs/"+files[entry])
        if blob["encoding"]!="base64":
            raise ValueError("Expected Git blob")
        raw = base64.b64decode("".join(blob["content"].split()),validate=True)
        if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!=files[entry]:
            raise ValueError("Build fingerprint mismatch")
        build = hashlib.sha256(raw).hexdigest()
    # Never persist source, private filenames, untrusted commit prose or dependency URLs.
    summary = f"{len(changed)} paths changed since audit. Entry fingerprint " + (
        "unchanged" if build==baseline["build"] else "changed or missing")
    return build,sorted(flags),summary


def observe(db, repo, read=fetch):
    head = read(repo,"commits/main")
    commit = sha(head["sha"])
    now = int(time.time())
    old = db.execute("SELECT * FROM reference_heads WHERE repo=?", (repo,)).fetchone()
    if commit == old["observed"]:
        info = None
    elif commit == BASE[repo]["sha"]:
        info = (BASE[repo]["build"],["history-change"],"Reference returned to baseline")
    else:
        info = inspect(repo,head,read)
    if info:
        build,flags,summary=info
        outcome="review" if set(flags)-{"reuse-unverified"} else ("passed" if local_contract() else "failed")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if info:
            db.execute("INSERT OR REPLACE INTO reference_checks VALUES(?,?,?,?,?,?)",
                       (repo,commit,ADAPTER_VERSION,os.getenv("TSU_TESTED_SHA",""),outcome,now))
            status = "candidate" if outcome=="passed" else "held"
            db.execute("INSERT OR IGNORE INTO reference_candidates VALUES(?,?,?,?,?,?,?)",
                       (repo,commit,build,json.dumps(flags),summary,status,now))
            db.execute("UPDATE reference_heads SET observed=?,build=?,status=? WHERE repo=?",
                       (commit,build,status,repo))
            db.execute("INSERT OR IGNORE INTO dealer_notices(chat,event,created) VALUES(?,?,?)",
                       (repo,status+" · "+commit[:12],now))
        db.execute("""UPDATE reference_heads SET checked=?,due=?,failures=0,
            status=CASE WHEN status='unavailable' THEN COALESCE((SELECT state FROM reference_candidates
                WHERE repo=? AND sha=?),'baseline') ELSE status END WHERE repo=?""",
                   (now,now+86400,repo,commit,repo))
    return commit


def accept(db, repo, policy, key, now):
    """Only docs-only tracking metadata may advance. Require external signed attestations."""
    verify_manifest(policy,key)
    if (policy.get("repo")!=repo or policy.get("action")!="reference-only"
            or type(policy.get("expires")) is not int or not now<policy["expires"]<=now+7*86400
            or not all(policy.get(k) is True for k in ("owner_approved","ci_passed","staging_passed","security_reviewed"))
            or sha(policy.get("adapter_sha"))!=os.environ.get("TSU_TESTED_SHA")):
        raise ValueError("Release evidence incomplete")
    if not db.execute("""SELECT 1 FROM reference_checks WHERE repo=? AND sha=? AND adapter=?
                      AND revision=? AND outcome='passed'""",
                      (repo,policy["sha"],ADAPTER_VERSION,policy["adapter_sha"])).fetchone():
        raise ValueError("Local adapter verification required for this revision")
    with db:
        db.execute("BEGIN IMMEDIATE")
        commit = sha(policy.get("sha"))
        if not db.execute("""UPDATE reference_candidates SET state='accepted'
                WHERE repo=? AND sha=? AND state='candidate' AND build=?""",
                (repo,commit,policy.get("build"))).rowcount:
            raise ValueError("Not an eligible candidate")
        if not db.execute("""UPDATE reference_heads SET previous=accepted,accepted=?,status='accepted'
                WHERE repo=? AND observed=? AND accepted=? AND status='candidate'""",
                (commit,repo,commit,sha(policy.get("previous")))).rowcount:
            raise ValueError("Reference changed during review")


def control(db, actor, repo, op):
    owner(actor)
    if repo not in BASE:
        raise ValueError("Unknown reference")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if op=="check":
            if not db.execute("""UPDATE reference_heads SET due=0,failures=0 WHERE repo=?
                    AND checked<=?""",(repo,int(time.time())-300)).rowcount:
                raise ValueError("Wait five minutes between checks")
        elif op=="rollback":
            if not db.execute("""UPDATE reference_heads SET accepted=previous,previous=NULL,status='rolled back'
                    WHERE repo=? AND previous IS NOT NULL""",(repo,)).rowcount:
                raise ValueError("No previous reference")
        else:
            raise ValueError("Unknown operation")
        audit(db,actor,"upstream_"+op,repo,{})


def tick(db):
    if os.getenv("UPSTREAM_WATCH_ENABLED")!="true":
        return
    now = int(time.time())
    for row in db.execute("""SELECT repo,failures FROM reference_heads
            WHERE due<=? AND failures<4 ORDER BY due LIMIT 1""",(now,)).fetchall():
        repo, failures = row
        with db:
            if not db.execute("UPDATE reference_heads SET due=? WHERE repo=? AND due<=?",
                              (now+300,repo,now)).rowcount:
                continue
        try:
            observe(db,repo)
        except Exception as err:
            auth = isinstance(err,KeyError) or isinstance(err,urllib.error.HTTPError) and err.code in (401,403,404)
            with db:
                db.execute("""UPDATE reference_heads SET status='unavailable',checked=?,failures=?,due=?
                              WHERE repo=?""",(now,4 if auth else failures+1,now+900*2**failures,repo))
                db.execute("INSERT OR IGNORE INTO dealer_notices(chat,event,created) VALUES(?,?,?)",
                           (repo,"reference check unavailable",now))
            continue
        policy = json.loads(os.getenv("REFERENCE_APPROVALS_JSON","{}")).get(repo)
        if policy and db.execute("SELECT 1 FROM reference_heads WHERE repo=? AND status='candidate'",(repo,)).fetchone():
            accept(db,repo,policy,os.environ["REFERENCE_APPROVAL_KEY"],now)


def report(db, actor):
    owner(actor)
    return {"enabled":os.getenv("UPSTREAM_WATCH_ENABLED")=="true",
            "adapter":ADAPTER_VERSION,
            "checks":[dict(r) for r in db.execute("SELECT * FROM reference_checks ORDER BY checked DESC LIMIT 12")],
            "heads":[dict(r) for r in db.execute("SELECT * FROM reference_heads ORDER BY repo")],
            "candidates":[dict(r) for r in db.execute("SELECT * FROM reference_candidates ORDER BY created DESC LIMIT 20")]}
