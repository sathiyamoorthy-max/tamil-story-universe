"""Host-only Oracle staging control. No Docker daemon changes or NGINX writes."""
import argparse
import fcntl
import getpass
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time

from stage_runtime import require, verify_db

CODE = Path(__file__).resolve().parent
ROOT = CODE.parents[1]  # <private root>/releases/<full sha>/staging.py
STATE = ROOT / "state"
CONFIG = STATE / "private.json"
REPO = "git@github.com:sathiyamoorthy-max/tamil-story-universe.git"
BRANCH = "owner-auto-route-intake"
MIB = 1024**2
# file limit -> (daemon media tmpfs, playback tmpfs, playback payload), all in MiB
TIERS = {200: (768, 320, 256), 500: (1152, 640, 576), 1000: (1664, 1152, 1088), 2000: (2816, 2176, 2112)}
PROOFS = {200: set(), 500: {100, 200}, 1000: {100, 200, 500}, 2000: {100, 200, 500, 1000}}
DOCKER = ["docker", "--host=unix:///var/run/docker.sock"]
HOST = {k: v for k, v in os.environ.items() if k in ("HOME", "USER", "PATH", "LANG", "SSH_AUTH_SOCK", "TERM")}
SHA = r"[0-9a-f]{40}"


def run(args, *, capture=False, env=None, **kwargs):
    result = subprocess.run(args, env=env or HOST, check=True,
                            **({"stdout": subprocess.PIPE} if capture else {}), **kwargs)
    return result.stdout.decode().strip() if capture else None


def docker(*args, **kwargs):
    return run([*DOCKER, *args], **kwargs)


def budget(tier):
    files, playback, quota = TIERS[tier]
    return dict(STAGE_FILE_MIB=tier, STAGE_FILES_MIB=files, STAGE_PLAYBACK_MIB=playback,
                STAGE_QUOTA_MIB=quota, STAGE_API_MEMORY=files+512, STAGE_WEB_MEMORY=playback+384)


def ram_cap(tier):
    limits = budget(tier)
    return limits["STAGE_API_MEMORY"] + limits["STAGE_WEB_MEMORY"] + 512 + 192


def capacity(tier, available, free, cpu_load):
    # Reserve at least 2 GiB for spikes in the OS and existing production services.
    needed = ram_cap(tier) + 2048
    require(available >= needed, f"Need {needed} MiB MemAvailable, found {available} MiB")
    require(free >= 12288, "Need 12 GiB free on both Docker and installation filesystems")
    require(cpu_load < 1.25, "Recent host CPU load is high. Retry in a quiet window")


def host_check(tier, port=None):
    require(platform.machine() in ("aarch64", "arm64") and (os.cpu_count() or 0) >= 2,
            "This installer requires ARM64 with at least two CPUs")
    require(os.geteuid() != 0, "Use an unprivileged staging owner with local Docker access")
    require(shutil.which("git") and shutil.which("docker"), "Git and Docker required")
    compose_version = docker("compose", "version", "--short", capture=True)
    require(tuple(int(x) for x in re.findall(r"\d+", compose_version)[:2]) >= (2, 24),
            "Docker Compose v2.24+ required")
    info = json.loads(docker("info", "--format", "{{json .}}", capture=True))
    require(info["Architecture"] in ("aarch64", "arm64") and info.get("MemoryLimit")
            and info.get("CpuCfsQuota") and info.get("PidsLimit"), "Docker resource control unavailable")
    if port is not None:
        require(1024 <= port <= 65535, "Invalid staging port")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
        published = docker("ps", "--filter", f"publish={port}", "--quiet", capture=True)
        require(not published, "Staging port is already published")
    available = int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())[1]) // 1024
    disk = Path(info["DockerRootDir"])
    # The Docker directory may be root-only. statvfs on its parent is safe only
    # when Docker uses the same device. Fail closed for an inaccessible mount.
    try:
        disk_free = shutil.disk_usage(disk).free
    except PermissionError:
        require(disk == Path("/var/lib/docker") and not any(
            line.split()[4] == str(disk) for line in Path("/proc/self/mountinfo").read_text().splitlines()),
            "Cannot verify Docker filesystem capacity")
        disk_free = shutil.disk_usage(disk.parent).free
    free = min(shutil.disk_usage(ROOT).free, disk_free) // MIB
    capacity(tier, available, free, os.getloadavg()[1])
    print(f"Host check passed. Available RAM {available} MiB, disk {free} MiB, stage cap {ram_cap(tier)} MiB")


def settings():
    def ask(label, pattern, private=False):
        value = (getpass.getpass if private else input)(label+" > ").strip()
        require(re.fullmatch(pattern, value), "Invalid "+label)
        return value
    require(sys.stdin.isatty(), "A private interactive terminal is required")
    print("Use only a fresh staging bot with no production poller, webhook or channels.")
    bot = ask("Dedicated test bot username without @", r"(?i)[a-z][a-z0-9_]{1,28}bot")
    token = ask("New test bot token", r"[1-9]\d{4,15}:[A-Za-z0-9_-]{24,100}", True)
    owner = ask("Test owner numeric ID", r"[1-9]\d{0,15}")
    reviewer = ask("Separate reviewer ID or blank", r"(?:[1-9]\d{0,15})?")
    require(owner != reviewer, "Reviewer must be independent")
    vault = ask("New private test channel ID", r"-100\d{1,16}")
    api_id = ask("Telegram application ID", r"[1-9]\d{0,9}", True)
    api_hash = ask("Telegram application hash", r"[a-fA-F0-9]{32}", True)
    port = int(ask("Unused loopback port, default 18091", r"\d{0,5}") or "18091")
    require(1024 <= port <= 65535, "Invalid port")
    mini = ask("Dedicated Mini App DNS hostname or blank for chat-only", r"[a-z0-9.-]{0,253}")
    web = ask("Separate test website hostname or blank", r"[a-z0-9.-]{0,253}")
    for hostname in (mini, web):
        if hostname:
            require("." in hostname and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x)
                                            for x in hostname.split(".")), "Invalid hostname")
    require(not web or (mini and web != mini), "Use separate hosts")
    alerts = ask("Notify test owner of disk pressure (yes/no, default no)",r"(?:yes|no)?")
    return dict(STAGE_OWNER_ALERTS="true" if alerts=="yes" else "false", STAGE_TEST_BOT=bot, STAGE_BOT_TOKEN=token, STAGE_APP_SECRET=secrets.token_hex(32),
                STAGE_API_ID=api_id, STAGE_API_HASH=api_hash, STAGE_OWNER_ID=owner,
                STAGE_REVIEWER_ID=reviewer, STAGE_VAULT_ID=vault, STAGE_PORT=port,
                STAGE_MINIAPP_URL="https://"+mini+"/" if mini else "", STAGE_WEBSITE_HOST=web)


def save(state):
    with tempfile.NamedTemporaryFile(mode="w", dir=STATE, delete=False) as tmp:
        json.dump(state, tmp)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, CONFIG)


def checkout(sha, *, fetch=False):
    require(re.fullmatch(SHA, sha), "Use a reviewed full lowercase commit SHA")
    directory = ROOT / "releases" / sha
    require(not directory.is_symlink(), "Unexpected release symlink")
    if not directory.exists():
        require(fetch, "Missing release checkout")
        run(["git", "clone", "--depth=1", "--single-branch", "--branch", BRANCH, REPO, str(directory)])
    require(run(["git", "rev-parse", "HEAD"], cwd=directory, capture=True) == sha and
            run(["git", "remote", "get-url", "origin"], cwd=directory, capture=True) == REPO and
            not run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=directory, capture=True),
            "Use an unmodified checkout of the reviewed branch SHA")
    return directory


def project(state):
    name = state["project"]
    require(re.fullmatch("tsu-lite-[a-f0-9]{12}", name), "Unexpected staging project")
    return name


def data_name(state, release):
    require(re.fullmatch("[a-f0-9]{12}", release["slot"]), "Unexpected database slot")
    return project(state)+"-data-"+release["slot"]


def compose(state, release, *args, **kwargs):
    directory = checkout(release["sha"])
    config = {**budget(release["tier"]), **state["settings"], "STAGE_DB_SLOT": release["slot"],
              "STAGE_APP_IMAGE": release["app"], "STAGE_API_IMAGE": state["api"]}
    env = {**HOST, **{k: str(v) for k, v in config.items() if k.startswith("STAGE_")}}
    return docker("compose", "--env-file", "/dev/null", "-p", project(state), "-f",
                  str(directory/"compose.staging.yaml"), "--profile", "poll", *args, env=env, **kwargs)


def build(directory, tag, filename):
    docker("build", "--platform", "linux/arm64", "--file", str(directory/filename),
           "--tag", tag, str(directory))
    return tag


def image_id(tag):
    meta = docker("image", "inspect", tag, "--format", "{{.Os}}/{{.Architecture}} {{.Id}}", capture=True)
    require(re.fullmatch(r"linux/arm64 sha256:[a-f0-9]{64}", meta), "ARM64 Linux image required")
    return meta.split()[1]


def create_release(state, sha):
    folder = checkout(sha, fetch=True)
    tag = project(state)+"-app:"+sha
    build(folder, tag, "Dockerfile.staging")
    return dict(sha=sha, app=tag, image_id=image_id(tag), slot=secrets.token_hex(6), tier=200)


def volume(state, release, new=False):
    name = data_name(state, release)
    if new:
        existing = docker("volume", "ls", "--format", "{{.Name}}", capture=True).splitlines()
        require(name not in existing, "Database slot already exists")
        docker("volume", "create", "--label", "tsu.lite="+project(state), name, capture=True)
    label = docker("volume", "inspect", name, "--format", '{{index .Labels "tsu.lite"}}', capture=True)
    require(label == project(state), "Database volume ownership mismatch")
    return name


def database(state, release, action, **io):
    require(image_id(release["app"]) == release["image_id"], "Staging image changed")
    name = volume(state, release)
    docker("run", "--rm", "-i", "--network", "none", "--read-only", "--cap-drop", "ALL",
           "--security-opt", "no-new-privileges", "--memory", "128m", "--cpus", "0.2",
           "--mount", "type=volume,source="+name+",target=/data", release["app"],
           "python", "-B", "stage_runtime.py", action, **io)


def backup(state, release):
    folder = STATE / "snapshots"
    folder.mkdir(mode=0o700, exist_ok=True)
    require(shutil.disk_usage(folder).free >= 8192*MIB, "Backup disk pressure")
    name = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())+"-"+secrets.token_hex(4)+".db"
    dest = folder / name
    tmp = folder / (name+".part")
    try:
        with tmp.open("xb") as output:
            database(state, release, "snapshot", stdout=output)
            output.flush()
            os.fsync(output.fileno())
        verify_db(tmp)
        with tmp.open("rb") as src:
            digest = hashlib.file_digest(src,"sha256").hexdigest()
        os.link(tmp, dest)
        dest.with_suffix(".sha256").write_text(digest+"  "+name+"\n")
    finally:
        tmp.unlink(missing_ok=True)
    print("Verified database-only snapshot", dest)
    return dest


def encrypt_snapshot(path, recipient):
    """Export a verified snapshot to a locally pinned public key. Never export credentials."""
    require(re.fullmatch("[0-9A-Fa-f]{40}",recipient),"Full trusted recipient fingerprint required")
    verify_db(path)
    dest=path.with_suffix(".db.gpg")
    with path.open("rb") as src, tempfile.NamedTemporaryFile(dir=path.parent) as tmp:
        require(hashlib.file_digest(src,"sha256").hexdigest()==path.with_suffix(".sha256").read_text().split()[0],
                "Snapshot checksum mismatch")
        src.seek(0)
        subprocess.run(["gpg","--no-options","--batch","--no-auto-key-locate","--no-auto-key-retrieve",
                        "--no-encrypt-to","--trust-model","always","--recipient",recipient,
                        "--output","-","--encrypt"],stdin=src,stdout=tmp,check=True)
        os.fsync(tmp.fileno())
        require(os.fstat(tmp.fileno()).st_size>0,"Empty encrypted snapshot")
        os.link(tmp.name,dest)
    print("Encrypted off-host export prepared",dest)
    return dest


def restore(state, release, path):
    verify_db(path)
    with path.open("rb") as source:
        require(hashlib.file_digest(source, "sha256").hexdigest() == path.with_suffix(".sha256").read_text().split()[0],
                "Snapshot checksum mismatch")
        source.seek(0)
        database(state, release, "restore", stdin=source)


def stop(state, release):
    # Only this project, without deleting any volumes, networks or images.
    compose(state, release, "stop", "bot", "worker", "catalogue", "telegram-bot-api")


def verify_limits(items, tier):
    limits = budget(tier)
    expected = {"telegram-bot-api": (limits["STAGE_API_MEMORY"], 250000000),
                "catalogue": (limits["STAGE_WEB_MEMORY"], 250000000),
                "worker": (512, 400000000), "bot": (192, 100000000)}
    for row in items:
        resources = docker("inspect", "--format",
                           "{{.HostConfig.Memory}} {{.HostConfig.NanoCpus}} {{.HostConfig.PidsLimit}} {{.State.OOMKilled}}",
                           row["ID"], capture=True)
        mem, cpu = expected[row["Service"]]
        require(resources == f"{mem*MIB} {cpu} 96 false", "Missing limits or OOM on "+row["Service"])


def health(state, release):
    rows = compose(state, release, "ps", "--format", "json", capture=True)
    items = json.loads(rows) if rows.startswith("[") else [json.loads(r) for r in rows.splitlines()]
    require({r["Service"] for r in items} == {"catalogue", "worker", "bot", "telegram-bot-api"} and
            all(r["State"] == "running" and r.get("Health") in ("", "healthy") for r in items),
            "Check staging container health")
    verify_limits(items,release["tier"])
    compose(state, release, "exec", "-T", "catalogue", "python", "stage_runtime.py", "check")
    compose(state, release, "exec", "-T", "catalogue", "python", "operations.py")
    docker("stats", "--no-stream", "--format", "{{.Name}} {{.CPUPerc}} {{.MemUsage}}",
           *[r["ID"] for r in items])


def start(state, release, *, before_poll=None):
    host_check(release["tier"], state["settings"]["STAGE_PORT"])
    require(image_id(state["api"]) == state["api_id"] and image_id(release["app"]) == release["image_id"],
            "Previously verified local image changed")
    volume(state, release)
    compose(state, release, "config", "--quiet")
    up = ("up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "180")
    try:
        compose(state, release, *up, "telegram-bot-api", "catalogue")
        compose(state, release, "exec", "-T", "catalogue", "python", "stage_runtime.py", "check")
        if before_poll:
            before_poll()
        compose(state, release, *up, "worker", "bot")
        health(state, release)
    except BaseException:
        stop(state, release)
        raise


def install(sha):
    require(not CONFIG.exists() and checkout(sha) == CODE, "Use a fresh staging root")
    config = settings()
    host_check(200, config["STAGE_PORT"])
    state = {"project": "tsu-lite-"+secrets.token_hex(6), "settings": config, "proofs": []}
    prefix = project(state)
    require(not docker("ps", "-aq", "--filter", "label=com.docker.compose.project="+prefix, capture=True)
            and not any(n.startswith(prefix) for n in docker("volume", "ls", "--format", "{{.Name}}", capture=True).splitlines()),
            "Project name already in use")
    print("Bot API 10.5. aiogram packages the ARM64 binary, pinned in Dockerfile.telegram.lite.")
    choice = input("Type aiogram to accept this package, or enter your trusted off-host local image ID (sha256:...) > ")
    if choice == "aiogram":
        state["api"] = build(CODE, prefix+"-api:10.5", "Dockerfile.telegram.lite")
    else:
        require(re.fullmatch(r"sha256:[0-9a-f]{64}", choice), "Trusted ARM64 image required")
        require(image_id(choice) == choice, "Unexpected image ID")
        state["api"] = prefix+"-api:custom"
        docker("tag", choice, state["api"])
    state["api_id"] = image_id(state["api"])
    command = ["run","--rm","--network","none","--read-only","--cap-drop","ALL",
               "--memory","128m","--cpus","0.25","--entrypoint","/usr/local/bin/telegram-bot-api",state["api"]]
    version = docker(*command, "--version", capture=True, stderr=subprocess.STDOUT)
    require("Bot API 10.5" in version, "Unexpected Bot API version")
    help_text = docker(*command, "--help", capture=True, stderr=subprocess.STDOUT)
    require(all(flag in help_text for flag in ("--local","--files-dir","--temp-dir")),
            "Unsupported Telegram binary")
    state["active"] = create_release(state, sha)
    volume(state, state["active"], new=True)
    save(state)
    print("Staging is prepared. No poller started.")


def switch(state, command, value):
    """Cut over after an explicit drain. Never rewrite a previous SQLite volume."""
    old = state["active"]
    if command == "update":
        require(value != old["sha"] and re.fullmatch(SHA, value), "Supply a new full reviewed SHA")
        head = run(["git", "ls-remote", REPO, "refs/heads/"+BRANCH], capture=True).split()
        require(head and head[0] == value, "Reviewed SHA does not match branch head")
        host_check(200)
        candidate = create_release(state, value)
        volume(state, candidate, new=True)
    elif command == "rollback":
        require("previous" in state, "No previous release")
        candidate = state["previous"]
        checkout(candidate["sha"])
        volume(state, candidate)
        require(image_id(candidate["app"]) == candidate["image_id"], "Previous image unavailable")
    else:
        tier = int(value)
        require(tier in TIERS and tier != old["tier"], "Select a different supported tier")
        require(PROOFS[tier] <= set(state["proofs"]), "Complete the smaller live staging probes first")
        if tier > old["tier"]:
            host_check(tier)
        candidate = dict(old, tier=tier)
    stop(state, old)
    # No automatic replay once candidate jobs might have external side effects.
    poll_possible = False
    def mark_poll():
        nonlocal poll_possible
        poll_possible = True

    try:
        snapshot = backup(state, old)
        if command == "update":
            restore(state, candidate, snapshot)
            start(state, candidate, before_poll=mark_poll)
        else:
            start(state, candidate)
    except Exception:
        if command == "update" and not poll_possible:
            stop(state, candidate)
            start(state, old)
            print("Staging update failed before polling. Restored healthy revision", old["sha"])
        elif poll_possible:
            print("Staging halted. Reconcile external actions before explicit recovery.")
        raise
    if command != "resize":
        state["previous"] = old
        state["proofs"] = []
    state["active"] = candidate
    save(state)


def probe(state, story, kind, episode, size):
    rel = state["active"]
    require(0 < size <= rel["tier"]*MIB and episode > 0, "Invalid test size or episode")
    compose(state, rel, "exec", "-T", "catalogue", "python", "stage_probe.py",
            story, kind, str(episode), str(size))
    for mb in (100, 200, 500, 1000):
        if size in (mb*1000000, mb*MIB) and mb not in state["proofs"]:
            state["proofs"].append(mb)
            save(state)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("start", "health", "backup", "nginx"):
        actions.add_parser(cmd)
    actions.add_parser("encrypted-backup").add_argument("recipient")
    actions.add_parser("install").add_argument("sha")
    for cmd in ("update", "rollback", "resize", "stop"):
        action = actions.add_parser(cmd)
        if cmd in ("update", "resize"):
            action.add_argument("value")
        action.add_argument("--drained", action="store_true", required=True,
                            help="Confirm staging intake is paused and active transfers have completed")
    test = actions.add_parser("probe")
    test.add_argument("story")
    test.add_argument("kind", choices=("audio","video"))
    test.add_argument("episode", type=int)
    test.add_argument("size", type=int)
    args = parser.parse_args()
    require(CODE.parent.name == "releases" and re.fullmatch(SHA,CODE.name),
            "Run from the isolated staging release directory")
    STATE.mkdir(mode=0o700, exist_ok=True)
    for folder in (ROOT, STATE):
        require(folder.stat().st_uid == os.geteuid() and not folder.is_symlink() and
                not (folder.stat().st_mode & 0o077), "Private staging directories must be mode 0700")
    with (STATE/"control.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.cmd == "install":
            return install(args.sha)
        require(CONFIG.is_file() and not CONFIG.is_symlink() and CONFIG.stat().st_mode & 0o077 == 0,
                "Missing or nonprivate staging configuration")
        state = json.loads(CONFIG.read_text())
        rel = state["active"]
        if args.cmd == "encrypted-backup":
            require(shutil.which("gpg") and re.fullmatch("[0-9A-Fa-f]{40}",args.recipient),
                    "Install GnuPG and supply a trusted public-key fingerprint")
            return encrypt_snapshot(backup(state,rel),args.recipient)
        if args.cmd == "probe":
            return probe(state, args.story, args.kind, args.episode, args.size)
        if args.cmd == "nginx":
            port = state["settings"]["STAGE_PORT"]
            print((checkout(rel["sha"])/"nginx.staging.conf").read_text().replace("127.0.0.1:18091", f"127.0.0.1:{port}"))
            return
        if args.cmd in ("update", "rollback", "resize"):
            return switch(state, args.cmd, getattr(args,"value",None))
        return {"start":start, "stop":stop, "health":health, "backup":backup}[args.cmd](state,rel)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        message = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        raise SystemExit("Staging check stopped. "+message) from None
