"""Executed in the exact candidate image, using the existing account. Never install into /app."""
import fcntl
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


def require(value):
    if not value:
        raise RuntimeError("window refused")


def identity(call, quiet=False):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    me = call("getMe")
    require(me.get("is_bot") is True and me["username"].casefold() == BOT)
    require(str(me["id"]) == token.partition(":")[0])
    webhook = call("getWebhookInfo")
    require(webhook["url"] == "")
    if quiet:
        require(webhook.get("pending_update_count") == 0)


def emit(event):
    print("TSU "+event, flush=True)


def owner_command(call, handle, db, owner, challenge, deadline):
    """Consume exactly one new owner challenge. Never skip a queued customer update."""
    while time.monotonic() < deadline:
        updates = call("getUpdates", limit=1, timeout=5)
        if not updates:
            continue
        require(len(updates) == 1)
        update, = updates
        msg = update.get("message", {})
        uid = update["update_id"]
        require(type(uid) is int and uid >= 0)
        require(msg.get("chat", {}).get("type") == "private" and msg["chat"]["id"] == owner)
        require(msg.get("from", {}).get("id") == owner and msg.get("text") == "/start "+challenge)
        require("successful_payment" not in msg and "refunded_payment" not in msg)
        # bot.handle uses the candidate's own native menu and sendMessage code.
        require(not any(k in msg for k in ("audio", "video", "document", "photo", "forward_origin")))
        handle(update, db)
        # Only successful processing advances the offset. Any returned next item is left pending.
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
        updates=bot.call("getUpdates",limit=1,timeout=5)
        if not updates:
            continue
        update,=updates
        ident=update["update_id"]
        require(type(ident) is int and ident>=0)
        events=native_step(bot,db,owner,update,marked)
        # Do not acknowledge any unrelated message, callback or transactional update.
        bot.call("getUpdates",offset=ident+1,limit=1,timeout=0)
        for event in sorted(events):
            emit(event)
        marked.update(events)
        if "native-finish" in marked:
            return
    raise TimeoutError


def trial():
    import logging
    import threading
    from werkzeug.serving import make_server, WSGIRequestHandler
    import bot
    from business_controls import bootstrap

    signal.signal(signal.SIGALRM, lambda *_: sys.exit(1))
    signal.alarm(480)
    owner = bootstrap()[0]
    require(owner and os.environ["STORY_DB"] == "/tmp/window.db")
    copy_frozen(Path("/data/store.db"), Path(os.environ["STORY_DB"]))
    from app import app
    identity(bot.call, quiet=True)
    from miniapp_mode import bot_only
    if bot_only():
        require(not bot.URL and not bot.LIVE)
    else:
        restrict(app, owner, int(time.time()))
    logging.disable(logging.CRITICAL)

    class Quiet(WSGIRequestHandler):
        def log(self, *args, **kw):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

    web = make_server("0.0.0.0", 8091, app, request_handler=Quiet)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    challenge = "tsu_"+secrets.token_hex(6)
    emit("challenge "+challenge)
    with closing(bot.connect(os.environ["STORY_DB"])) as db:
        owner_command(bot.call, lambda u,c: owner_reply(bot, owner, u, c), db, owner, challenge, time.monotonic()+180)
        if bot_only():
            emit("owner-reply")
            native_checks(bot,db,owner,time.monotonic()+440)
            while True:
                time.sleep(2)
    # Existing HTTPS origin, no BotFather or persistent menu configuration changes.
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
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        if mode == "poll":
            poll()
        elif mode == "snapshot":
            snapshot()
        elif mode == "trial":
            trial()
        elif mode == "identity":
            import bot
            identity(bot.call)
            emit("identity")
        else:
            raise ValueError()
    except SystemExit:
        raise
    except HTTPError as exc:
        emit("conflict" if exc.code == 409 else "refused")
        sys.exit(1)
    except BaseException:
        # Network exceptions can contain a bot token. Never print them.
        emit("refused")
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1])
