"""Owner-operated File Copy and SavePro adapters for authorized catalogue exports only.

Run in the owner's private OS account. No Telegram sessions, remote calls, bot tokens,
production paths or media bytes. Signing an export grants no application-side authority.
"""
import fcntl
import hmac
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import time

LIMIT = 262144
INTERFACES = {"file-copy", "save-pro"}


def require(value):
    if not value:
        raise ValueError("Rejected export or policy")


def canonical(obj):
    return json.dumps({k:v for k,v in obj.items() if k != "signature"}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def signature(obj, key):
    return hmac.digest(key.encode(), canonical(obj), "sha256").hex()


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def folder(path):
    st = path.lstat()
    require(stat.S_ISDIR(st.st_mode) and path == path.resolve()
            and st.st_uid == os.getuid() and not st.st_mode & 0o077)


def load(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
                and not st.st_mode & 0o077 and 0 < st.st_size <= LIMIT)
        raw = f.read(LIMIT+1)
    require(len(raw) <= LIMIT)
    return json.loads(raw, object_pairs_hook=unique)


def write(path, data):
    require(len(data) <= LIMIT)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def label(value, limit):
    require(type(value) is str and value.strip() == value and 0 < len(value) <= limit
            and value.isprintable() and "|" not in value)
    return value


def validate(policy, source, doc, now):
    require(type(doc) is dict and type(policy) is dict and policy["authorized"] is True)
    require(type(policy["valid_from"]) is int and type(policy["expires"]) is int
            and 0 < policy["valid_from"] <= now < policy["expires"])
    require(policy["interface"] in INTERFACES and doc["interface"] == policy["interface"])
    require(doc["source"] == source and doc["authorized"] is True and doc["protected"] is False)
    require(doc["rights_reference"] == label(policy["rights_reference"],240))
    require(set(doc) == {"source","interface","rights_reference","authorized","protected",
                         "sequence","created","items","signature"})
    require(hmac.compare_digest(doc["signature"], signature(doc,policy["input_key"])))
    require(type(doc["sequence"]) is int and 0 < doc["sequence"] < 2**53)
    require(type(doc["created"]) is int and max(policy["valid_from"],now-604800) <= doc["created"]
            <= now+300 and doc["created"] < policy["expires"])
    require(type(doc["items"]) is list and 0 < len(doc["items"]) <= 500)
    slots = set()
    for item in doc["items"]:
        required = {"provider_id","language","edition","release","kind","complete","quality","episodes"}
        require(required <= set(item) <= required | {"sha256"})
        provider = label(item["provider_id"],80)
        lang, edition = label(item["language"],12), label(item["edition"],40)
        require(policy["titles"][provider] == [lang,edition] and lang.casefold() == lang
                and edition.casefold() == edition)
        require(item["kind"] in ("audio","video") and item["release"] in ("regular","advance")
                and type(item["quality"]) is int and 0 <= item["quality"] <= 100
                and type(item["complete"]) is bool)
        numbers = set()
        for part in label(item["episodes"],8192).split(","):
            match = re.fullmatch(r"([1-9][0-9]{0,5})(?:-([1-9][0-9]{0,5}))?", part.strip())
            require(match)
            a, b = int(match[1]), int(match[2] or match[1])
            require(a <= b and len(slots)+b-a+1 <= 10000)
            for n in range(a,b+1):
                slot = (provider,item["kind"],n)
                require(slot not in slots)
                slots.add(slot)
                numbers.add(str(n))
        hashes = item.get("sha256",{})
        require(type(hashes) is dict and set(hashes) <= numbers
                and all(re.fullmatch("[0-9a-f]{64}",x) for x in hashes.values()))
    # Keep the full metadata, but do not export the owner's private rights reference.
    out = {k:doc[k] for k in ("sequence","created","source","items","protected","authorized")}
    out["signature"] = signature(out,policy["worker_key"])
    return out


def native_text(doc):
    # The native text format cannot encode digests. Never silently weaken a signed feed.
    require(not any(row.get("sha256") for row in doc["items"]))
    lines = [f'{doc["source"]} | {doc["sequence"]} | CONFIRM REPLACE']
    for row in doc["items"]:
        lines.append(" | ".join([row["provider_id"],row["language"],row["edition"],row["kind"],
                                 row["release"],str(row["quality"]),
                                 "complete" if row["complete"] else "partial",row["episodes"]]))
    body = "\n".join(lines)
    require(len(body.encode("utf-16-le")) <= 8000)
    return body.encode()


def prepare(root):
    folder(root)
    inbox, out = root/"incoming", root/"prepared"
    for path in (inbox,out):
        folder(path)
    # One process per private spool. No changes to existing bot paths.
    with os.fdopen(
            os.open(root/"owner.json",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        cfg = load(root/"owner.json")
        require(type(cfg["owner_uid"]) is int and cfg["owner_uid"] == os.getuid())
        policies = cfg["sources"]
        require(type(policies) is dict and 1 <= len(policies) <= 100)
        keys = [policy[k] for policy in policies.values() for k in ("input_key","worker_key")]
        require(len(set(keys)) == len(keys) and all(re.fullmatch("[0-9a-f]{64}", k) for k in keys))
        require(all(re.fullmatch("-100[0-9]{1,16}", chat) for chat in policies))
        summary = {"prepared":0,"unchanged":0,"held":0}
        for chat, policy in policies.items():
            try:
                doc = validate(policy,chat,load(inbox/(chat+".json")),int(time.time()))
                target = out/(chat+".json")
                if os.path.lexists(target):
                    old = load(target)
                    require(old["source"] == chat and
                            hmac.compare_digest(signature(old,policy["worker_key"]),old["signature"]))
                    if doc == old:
                        summary["unchanged"] += 1
                        continue
                    require(doc["sequence"] > old["sequence"])
                write(target,json.dumps(doc,ensure_ascii=False,separators=(",",":")).encode())
                summary["prepared"] += 1
            except (ValueError,TypeError,KeyError,OSError,RecursionError):
                summary["held"] += 1
        return summary


def check_contract():
    """No customer or provider input. Verify only the trusted TSU adapter and receiver."""
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from source_trust import verify_manifest
    from dealers import expand,select
    for interface in sorted(INTERFACES):
        policy=dict(input_key=os.urandom(32).hex(),worker_key=os.urandom(32).hex(),interface=interface,
                    authorized=True,valid_from=10,expires=20,rights_reference="fixture",titles={"story":["ta","main"]})
        row=dict(provider_id="story",language="ta",edition="main",quality=80,complete=True,
                 release="regular",kind="audio",episodes="102,105-110")
        doc=dict(source="-1001",interface=interface,authorized=True,protected=False,rights_reference="fixture",
                 sequence=1,created=15,items=[row])
        doc["signature"]=signature(doc,policy["input_key"])
        feed=validate(policy,"-1001",doc,15)
        verify_manifest(feed,policy["worker_key"])
        require(expand(feed["items"][0]["episodes"])=={102,*range(105,111)})
        for change in ({"protected":True},{"authorized":False},{"items":[row,row]}):
            bad=dict(doc,**change)
            bad["signature"]=signature(bad,policy["input_key"])
            try:validate(policy,"-1001",bad,15)
            except ValueError:continue
            raise ValueError("Expected a hold")
        require(select([dict(row,digest="a"*64),dict(row,digest="b"*64)])[0]=="conflict")


if __name__ == "__main__":
    if sys.argv[1:]==["--check-contract"]:
        check_contract()
        print("verified")
        sys.exit(0)
    try:
        os.umask(0o077)
        result = prepare(Path(sys.argv[1]))
        print(json.dumps(result,sort_keys=True))
        sys.exit(2 if result["held"] else 0)
    except Exception:
        print("HOLD  Check private directories, source policy and keys",file=sys.stderr)
        sys.exit(1)
