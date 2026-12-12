"""Mini App integration control plane. No guest/web login or delegated staff permissions."""
import sqlite3
from contextlib import closing
from flask import request, abort

import dealers
import media_passes
import upstream_watch


def install(app,db,owner_user,action):
    @app.route("/api/owner/integrations", methods=["GET","POST"])
    def integrations():
        uid = owner_user()
        with closing(db()) as c:
            if request.method=="GET":
                before=request.args.get("before",str(2**63-1))
                if not before.isascii() or not before.isdigit() or len(before)>19 or not 0<int(before)<2**63:
                    abort(400)
                return {**dealers.dashboard(c,uid), "updates":upstream_watch.report(c,uid),
                    "alerts":[dict(r) for r in c.execute("SELECT chat,event,created FROM dealer_notices ORDER BY created DESC LIMIT 30")],
                    "customers":media_passes.directory(c,uid,int(before)),
                    "prices":[dict(r) for r in c.execute("""SELECT sid,kind,plan,rupees,stars,enabled
                        FROM media_prices JOIN media_scopes USING(scope) ORDER BY sid,kind,plan LIMIT 500""")],
                    "windows":[dict(r) for r in c.execute("SELECT * FROM advance_windows ORDER BY opens DESC LIMIT 100")]}
            v = action()
            op = v.get("operation")
            chat = v.get("chat")
            try:
                if op=="register":
                    dealers.register(c,uid,v)
                elif op=="map":
                    dealers.mapping(c,uid,v)
                elif op=="state":
                    dealers.change(c,uid,chat,v.get("state"))
                elif op=="snapshot":
                    return {"count":dealers.publish(c,chat,v.get("snapshot"),actor=uid)}
                elif op=="compare":
                    return dealers.compare(c,uid,dealers.label(v.get("sid")),v.get("kind"),v.get("first"),v.get("last"))
                elif op in ("check","rollback"):
                    upstream_watch.control(c,uid,v.get("repo"),op)
                elif op=="price":
                    media_passes.price(c,uid,v)
                elif op=="window":
                    media_passes.window(c,uid,v)
                elif op in ("grant","revoke"):
                    media_passes.courtesy(c,uid,v)
                elif op=="expense":
                    media_passes.expense(c,uid,v)
                else:
                    abort(400)
            except sqlite3.IntegrityError:
                return {"error":"Duplicate reference or conflicting mapping"},409
            except (TypeError,KeyError,sqlite3.ProgrammingError,OverflowError):
                return {"error":"Invalid integration request"},400
            except ValueError as exc:
                return {"error":str(exc)[:140]},400
        return {"ok":True}
