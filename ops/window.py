"""Executed in the exact candidate image, using the existing account. Never install into /app."""
import fcntl
import hashlib
import http.client
import json
import logging
import threading
import os
import re
from pathlib import Path
import secrets
import signal
import shutil
import sqlite3
import sys
import time
from urllib.error import HTTPError
from contextlib import closing

BOT = "tamilstoryuniversebot"


# Same protocol in the controller and inside python -c. No raw diagnostic strings.
STAGES = frozenset("""
launch limits database-copy snapshot-input snapshot-digest sqlite-check imports
owner-config app-start get-me account webhook pending-updates bot-only web-mode
bind listener health open-db diagnostic-poll diagnostic-menu diagnostic-ready challenge poll-owner
validate-owner owner-response acknowledge-owner poll-native native-step acknowledge-native
miniapp-link complete timeout host-create host-start host-monitor host-stop host-recover
host-snapshot host-validate
""".split())
SOURCES = frozenset("""
window.py release.py app.py bot.py store.py gateway.py business_controls.py
channel_ui.py channel_sync.py provider_hub.py telegram_panels.py
miniapp_mode.py native_menu.py native_delivery.py native_office.py chat_library.py
payment_cards.py serving.py request.py client.py server.py socket.py ssl.py
threading.py shutil.py pathlib.py subprocess.py other
""".split())
EXCEPTIONS = frozenset("""
ArithmeticError AssertionError AttributeError BlockingIOError BrokenPipeError ChildProcessError
ConnectionError ConnectionRefusedError ConnectionResetError DatabaseError DataError FileExistsError
FileNotFoundError HTTPError HTTPException Hold ImportError IntegrityError InterfaceError
InterruptedError IsADirectoryError JSONDecodeError KeyError KeyboardInterrupt LookupError
MemoryError ModuleNotFoundError NameError NotADirectoryError OSError OperationalError
OverflowError PermissionError ProgrammingError RemoteDisconnected RuntimeError SSLError
SSLCertVerificationError SyntaxError SystemExit TimeoutError TypeError URLError UnicodeDecodeError
UnicodeEncodeError ValueError gaierror OtherError
""".split())
_stage = "launch"
_stream = None


def stage(name):
    global _stage
    if name not in STAGES:
        raise RuntimeError()
    if _stream is not None and name != _stage:
        emit("stage "+name)
    _stage = name


def error_fields(exc):
    # Never include exception args, str(exc), traceback text, API responses or local variables.
    name = type(exc).__name__
    source, line = "other", 0
    tb = exc.__traceback__
    while tb:
        code = tb.tb_frame.f_code
        file = code.co_filename
        file = "window.py" if file == "<string>" else Path(file).name
        if file in SOURCES and code.co_name not in ("require", "expired"):
            source, line = file, tb.tb_lineno
        tb = tb.tb_next
    status = exc.code if isinstance(exc, HTTPError) else 0
    errno = exc.errno if isinstance(exc, OSError) else 0
    return (name if name in EXCEPTIONS else "OtherError", source, line,
            status if type(status) is int and 100<=status<=599 else 0,
            errno if type(errno) is int and 0<errno<4096 else 0)


def require(value):
    if not value:
        raise RuntimeError("window refused")


def identity(call, quiet=False):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    stage("get-me")
    me = call("getMe")
    stage("account")
    require(me.get("is_bot") is True and me["username"].casefold() == BOT)
    require(str(me["id"]) == token.partition(":")[0])
    stage("webhook")
    webhook = call("getWebhookInfo")
    require(webhook["url"] == "")
    if quiet:
        stage("pending-updates")
        count = webhook.get("pending_update_count")
        require(type(count) is int and count == 0)


def emit(event):
    print("TSU "+event, file=_stream or sys.stdout, flush=True)


def owner_command(call, handle, db, owner, challenge, deadline):
    """Consume exactly one new owner challenge. Never skip a queued customer update."""
    while time.monotonic() < deadline:
        stage("poll-owner")
        updates = first_poll(call)
        if not updates:
            continue
        stage("validate-owner")
        require(len(updates) == 1)
        update, = updates
        require(set(update)=={"update_id","message"})
        msg = update.get("message", {})
        uid = update["update_id"]
        require(type(uid) is int and uid >= 0)
        require(msg.get("chat", {}).get("type") == "private" and msg["chat"]["id"] == owner)
        require(msg.get("from", {}).get("id") == owner and msg.get("text") == "/start "+challenge)
        require("successful_payment" not in msg and "refunded_payment" not in msg)
        # bot.handle uses the candidate's own native menu and sendMessage code.
        require(not any(k in msg for k in ("audio", "video", "document", "photo", "forward_origin")))
        stage("owner-response")
        handle(update, db)
        # Only successful processing advances the offset. Any returned next item is left pending.
        stage("acknowledge-owner")
        call("getUpdates", offset=uid+1, limit=1, timeout=0)
        return
    raise TimeoutError


def owner_reply(bot, owner, update, db):
    # The application can catch a delivery failure and send an error message.
    # Count only the expected successful Telegram API responses for this owner.
    sent = []
    original = bot.call

    def checked(method, **data):
        require(method == "sendMessage" and data["chat_id"] == owner)
        if not sent and os.getenv("TSU_RELEASE_MODE")=="bot-only":
            kb=data.get("reply_markup",{})
            require(kb.get("keyboard") and kb.get("resize_keyboard") is True
                    and kb.get("one_time_keyboard") is True and kb.get("is_persistent") is False
                    and kb.get("input_field_placeholder"))
        result = original(method, **data)
        require(result["chat"]["id"] == owner and result["message_id"] > 0)
        sent.append(result.get("text", ""))
        return result

    bot.call = checked
    try:
        bot.handle(update, db)
    finally:
        bot.call = original
    require(len(sent) == 2 and "Owner access verified" in sent[0] and "OWNER CONTROL CENTRE" in sent[1])


def restrict(app, owner, opened, mark=emit):
    from flask import request, session, abort
    from telegram_auth import authenticate
    app.config["SESSION_COOKIE_NAME"] = "tsu_window_"+secrets.token_hex(8)
    app.config["MAX_CONTENT_LENGTH"] = 16384

    @app.before_request
    def window_only():
        if request.method == "GET" and request.path in ("/", "/assets/commerce.js", "/health"):
            return
        if request.path == "/login" and request.method == "POST":
            try:
                data = (request.get_json(silent=True) or {})["initData"]
                uid = authenticate(data, os.environ["TELEGRAM_BOT_TOKEN"])
                from urllib.parse import parse_qs
                if int(parse_qs(data)["auth_date"][0]) < opened-5:
                    abort(403)
            except (ValueError, KeyError, TypeError, IndexError):
                abort(403)
            if uid != owner:
                abort(403)
            return
        if session.get("uid") != owner or session.get("method") != "telegram":
            abort(401)
        if request.method not in ("GET", "HEAD"):
            abort(403)
        # GET endpoints capable of exporting private evidence are not part of this drill.
        if not (request.path in ("/api/stories", "/api/library", "/api/notifications", "/api/owner/payments",
                                 "/api/owner/series", "/api/owner/integrations", "/api/admin/package",
                                 "/api/admin/report", "/api/admin/payments", "/api/offers", "/api/trending", "/api/renewal")
                or request.path.startswith(("/api/episodes/", "/api/videos/", "/api/access/",
                                            "/api/episode-progress/", "/api/next/", "/api/previous/",
                                            "/covers/", "/watch/", "/listen/"))):
            abort(403)

    @app.after_request
    def evidence(response):
        if session.get("uid") == owner and session.get("method") == "telegram" and response.status_code == 200:
            name = {"/login":"signed-login", "/api/stories":"library",
                    "/api/owner/integrations":"owner-panel"}.get(request.path)
            if name:
                mark(name)
        if response.status_code == 206 and request.path.startswith(("/watch/", "/listen/")):
            mark("range-response")
        return response


def copy_frozen(source, target):
    """Caller has stopped every writer. Replay WAL only inside the private tmpfs."""
    require(os.statvfs(source.parent).f_flag & os.ST_RDONLY)
    require(source.is_file() and not os.path.lexists(str(source)+"-journal"))
    wal = Path(str(source)+"-wal")

    def fingerprint():
        result = {}
        for f in (source, wal):
            require(not f.is_symlink())
            if f.exists():
                require(f.is_file())
                st = f.stat()
                result[f] = (st.st_ino, st.st_mtime_ns, st.st_size)
        return result

    before = fingerprint()
    require(sum(v[2] for v in before.values()) < 320*1024**2)
    for path in before:
        with path.open("rb") as src, Path(str(target)+str(path)[len(str(source)):]).open("xb") as dest:
            shutil.copyfileobj(src, dest, 1024*1024)
    require(before == fingerprint())
    check_scratch(target)


def check_scratch(target):
    stage("sqlite-check")
    with closing(sqlite3.connect(target)) as db:
        require(db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0)
        require(db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete")
        require(db.execute("PRAGMA quick_check").fetchall() == [("ok",)])


def snapshot():
    target = Path("/tmp/backup.db")
    copy_frozen(Path("/data/store.db"), target)
    with target.open("rb") as src:
        shutil.copyfileobj(src, sys.stdout.buffer, 1024*1024)


NATIVE_COMMANDS = {
    "/channels": ("சேனல்கள்", "native-channels"),
    "/integrations": ("Integration Centre", "native-integrations"),
    "/dealers": ("Dealer centre", "native-dealers"),
    "/myplan": ("My Plan", "native-plan"),
    "/my_library": ("My Library", "native-library"),
    "/stories": ("தமிழ் Story Universe", "native-stories"),
}


def native_step(bot, db, owner, update, marked):
    """Only harmless owner reads. Use real return values, never count requested actions as proof."""
    require(set(update) in ({"update_id","message"},{"update_id","callback_query"}))
    callback = update.get("callback_query")
    msg = callback["message"] if callback else update["message"]
    actor = callback or msg
    require(actor.get("from",{}).get("id")==owner and msg["chat"].get("type")=="private"
            and msg["chat"]["id"]==owner)
    command = None
    if callback:
        require(re.fullmatch(r"(?:story:[A-Za-z0-9_-]{1,40}|lib:[0-9]{1,6}|nav:library(?::[0-9]{1,4})?"
                             r"|nav:(?:stories|dealers|plan|noop)|ep:[av]:[A-Za-z0-9_-]{1,40}:[0-9]{1,7}"
                             r"|eps:[av]:[A-Za-z0-9_-]{1,40}:[0-9]{1,7}:[0-9]{1,7})",callback["data"]))
    else:
        require(not any(k in msg for k in ("successful_payment","refunded_payment","audio","video",
                                          "document","photo","forward_origin","web_app_data")))
        command=msg.get("text")
        if command=="📚 Stories":
            command="/stories"
        require(command in NATIVE_COMMANDS or command=="/finish")
    original=bot.call
    if command=="/finish":
        missing=[cmd for cmd,(_,name) in NATIVE_COMMANDS.items() if name not in marked]
        result=original("sendMessage",chat_id=owner,protect_content=True,
                        text=("முதலில் அனுப்பவும் " + " ".join(missing) if missing else
                              "நேரடிச் சோதனை முடிந்தது. அசல் சேவைகள் மீளும் வரை காத்திருக்கவும்."))
        require(result["chat"]["id"]==owner and result["message_id"]>0)
        return set() if missing else {"native-finish"}

    events=set()
    def checked(method, **data):
        require(method in ("answerCallbackQuery","sendMessage","editMessageText","editMessageReplyMarkup",
                           "sendPhoto","sendAudio","sendVideo"))
        if method=="answerCallbackQuery":
            require(callback and callback["id"]==data["callback_query_id"])
        else:
            require(data["chat_id"]==owner and "web_app" not in str(data.get("reply_markup",{})))
        if method in ("sendAudio","sendVideo"):
            require(data.get("protect_content") is True)
        result=original(method,**data)
        if method in ("sendMessage","editMessageText","sendAudio","sendVideo"):
            require(result["chat"]["id"]==owner and result["message_id"]>0)
            if command and NATIVE_COMMANDS[command][0] in result.get("text",""):
                events.add(NATIVE_COMMANDS[command][1])
            if method in ("sendAudio","sendVideo") and result.get("has_protected_content") is True:
                events.add("protected-media")
        return result

    bot.call=checked
    try:
        bot.handle(update,db)
    finally:
        bot.call=original
    if command:
        require(NATIVE_COMMANDS[command][1] in events)
    return events


def native_checks(bot, db, owner, deadline):
    marked=set()
    while time.monotonic()<deadline:
        stage("poll-native")
        updates=bot.call("getUpdates",limit=1,timeout=5)
        if not updates:
            continue
        stage("native-step")
        update,=updates
        ident=update["update_id"]
        require(type(ident) is int and ident>=0)
        events=native_step(bot,db,owner,update,marked)
        # Do not acknowledge any unrelated message, callback or transactional update.
        stage("acknowledge-native")
        bot.call("getUpdates",offset=ident+1,limit=1,timeout=0)
        for event in sorted(events):
            emit(event)
        marked.update(events)
        if "native-finish" in marked:
            return
    raise TimeoutError


def read_snapshot(stream, target, expected):
    stage("snapshot-input")
    require(re.fullmatch("[0-9a-f]{64}", expected))
    digest = hashlib.sha256()
    size = 0
    with target.open("xb") as dest:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            size += len(chunk)
            require(size < 320*1024**2)
            digest.update(chunk)
            dest.write(chunk)
    stage("snapshot-digest")
    require(size and secrets.compare_digest(digest.hexdigest(), expected))
    check_scratch(target)


def restrict_diagnostic(bot):
    # Two independent guards. No Telegram writes or real poll are possible in this mode.
    import gateway
    original, request = bot.call, gateway.request
    permitted = ("getMe","getWebhookInfo")
    urls = {gateway.CLOUD+"/bot"+bot.TOKEN+"/"+name for name in permitted}

    def read_only(method, **params):
        require(method in permitted and not params)
        return original(method)

    def transport(req, timeout):
        require(req.full_url in urls and req.data == b"{}")
        return request(req, timeout=timeout)

    bot.call = read_only
    gateway.request = transport


def probe_poll(bot, db, owner):
    # Exercise the identical first polling boundary using one empty local response.
    called = False

    def empty(method, **params):
        nonlocal called
        require(not called and method=="getUpdates" and params=={"limit":1,"timeout":5})
        called = True
        return []

    stage("diagnostic-poll")
    require(type(owner) is int and 0<owner<2**52)
    db.execute("SELECT 1 FROM stories LIMIT 1").fetchone()
    updates = first_poll(empty)
    require(called and updates == [])
    # Exercise the same owner handler on tmpfs. No challenge, external send, offset or
    # live event can result from this synthetic request, even with an active production bot.
    stage("diagnostic-menu")
    def offline(method, **data):
        require(method=="sendMessage" and data["chat_id"]==owner)
        return {"chat":{"id":owner},"message_id":1,"text":data["text"]}

    update={"message":{"chat":{"type":"private","id":owner},"from":{"id":owner},
                       "text":"/start diagnostic"}}
    previous=bot.call
    try:
        bot.call=offline
        owner_reply(bot,owner,update,db)
        update["update_id"]=0  # local-only diagnostic, never passed to getUpdates
        update["message"]["text"]="/channels"
        require(native_step(bot,db,owner,update,set())=={"native-channels"})
    finally:
        bot.call=previous


def first_poll(call):
    return call("getUpdates", limit=1, timeout=5)


def expired(*_):
    raise TimeoutError()


def trial(digest=None):
    stage("limits")
    signal.signal(signal.SIGALRM, expired)
    signal.alarm(120 if digest else 480)
    require(os.environ["STORY_DB"] == "/tmp/window.db")
    target = Path("/tmp/window.db")
    if digest is not None:
        require(os.environ["TSU_RELEASE_MODE"]=="bot-only")
        read_snapshot(sys.stdin.buffer,target,digest)
    else:
        stage("database-copy")
        copy_frozen(Path("/data/store.db"),target)
    # No app import may create a new DB before the exclusive scratch copy.
    stage("imports")
    from werkzeug.serving import make_server, WSGIRequestHandler
    import bot
    from business_controls import bootstrap
    from miniapp_mode import bot_only
    if digest is not None:
        restrict_diagnostic(bot)
    stage("owner-config")
    owner = bootstrap()[0]
    require(owner and bot.DB==str(target))
    stage("app-start")
    from app import app
    if bot_only():
        stage("bot-only")
        require(not bot.URL and not bot.LIVE)
    else:
        stage("web-mode")
        restrict(app, owner, int(time.time()))

    class Quiet(WSGIRequestHandler):
        def log(self, *args, **kw):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

    stage("bind")
    web = make_server("0.0.0.0", 8091, app, request_handler=Quiet)
    stage("listener")
    listener=threading.Thread(target=web.serve_forever, daemon=True)
    listener.start()
    stage("health")
    with closing(http.client.HTTPConnection("127.0.0.1",8091,timeout=5)) as conn:
        conn.request("GET","/health")
        response=conn.getresponse()
        require(response.status==200 and json.loads(response.read(1024)).get("status")=="ok")
    stage("open-db")
    with closing(bot.connect(str(target))) as db:
        # Check the queue as late as possible, including for non-disruptive diagnostics.
        identity(bot.call, quiet=True)
        require(listener.is_alive())
        if digest is not None:
            probe_poll(bot,db,owner)
            stage("diagnostic-ready")
            emit("diagnostic-ready")
            return
        stage("challenge")
        challenge = "tsu_"+secrets.token_hex(6)
        emit("challenge "+challenge)
        owner_command(bot.call, lambda u,c: owner_reply(bot, owner, u, c), db, owner, challenge, time.monotonic()+180)
        if bot_only():
            emit("owner-reply")
            native_checks(bot,db,owner,time.monotonic()+440)
            stage("complete")
            while True:
                time.sleep(2)
    # Existing HTTPS origin, no BotFather or persistent menu configuration changes.
    stage("miniapp-link")
    require(bot.URL and bot.URL.startswith("https://"))
    result = bot.call("sendMessage", chat_id=owner, text="TSU · தற்காலிக உரிமையாளர் சோதனை",
                      reply_markup={"inline_keyboard":[[{"text":"Mini App திறக்கவும்",
                                                         "web_app":{"url":bot.URL}}]]})
    require(result["chat"]["id"] == owner and result["message_id"] > 0)
    emit("owner-reply")
    while True:
        time.sleep(2)


def guard_conflicts(request, suspend):
    def guarded(req, timeout):
        try:
            return request(req, timeout=timeout)
        except HTTPError as exc:
            if exc.code == 409 and getattr(req, "full_url", req).endswith("/getUpdates"):
                suspend()
            raise
    return guarded


def poll():
    """Keep the exclusive lease for the entire production polling process."""
    import runpy
    import bot
    lock = os.open("/data/.tsu-poller.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    identity(bot.call)
    import bot_heartbeat
    import gateway

    def suspend():
        emit("conflict")
        bot_heartbeat.reset()
        # Do not enter the app retry loop or Docker restart loop on a competing poller.
        while True:
            time.sleep(60)

    gateway.request = guard_conflicts(gateway.request, suspend)
    runpy.run_path("/app/bot.py", run_name="__main__")


def main(mode):
    global _stream
    if mode in ("trial","diagnose","identity","identity-quiet"):
        # Only the controller protocol can reach Docker logs. Suppress library traces too.
        _stream=sys.stdout
        sys.stdout=sys.stderr=open(os.devnull,"w")
        logging.disable(logging.CRITICAL)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        if mode == "poll":
            poll()
        elif mode == "snapshot":
            snapshot()
        elif mode == "trial":
            trial()
        elif mode == "diagnose":
            require(len(sys.argv)==3)
            trial(sys.argv[2])
        elif mode in ("identity","identity-quiet"):
            stage("imports")
            import bot
            identity(bot.call,quiet=mode=="identity-quiet")
            emit("identity")
        else:
            raise ValueError()
    except BaseException as exc:
        if isinstance(exc,SystemExit) and exc.code == 0:
            raise
        if _stream is not None:
            fields = error_fields(exc)
            emit("failure "+_stage+" "+" ".join(map(str,fields)))
        emit("conflict" if isinstance(exc,HTTPError) and exc.code==409 else "refused")
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1])
