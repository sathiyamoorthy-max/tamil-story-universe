"""Edit inline navigation panels in place; never edit payments or media."""
import urllib.error,json
def compact_rows(buttons):
    # Six stories per screen, at most two per row.
    return [buttons[i:i+2] for i in range(0,len(buttons),2)]
def edit_panel(call,q,uid):
    msg=q.get("message",{})
    mid=msg.get("message_id")
    used=False
    def wrapped(method,**kw):
        nonlocal used
        markup=kw.get("reply_markup",{})
        if not used and type(mid)==int and msg.get("text") and method=="sendMessage" and kw.get("chat_id")==uid and "inline_keyboard" in markup:
            used=True
            try:
                return call("editMessageText",chat_id=uid,message_id=mid,text=kw["text"],reply_markup=markup)
            except urllib.error.HTTPError as exc:
                if exc.code!=400:raise
                try:description=json.loads(exc.read(4096)).get("description","")
                except Exception:description=""
                if "message is not modified" in description.lower():return None
                # Old or non-editable panel: send one new panel instead.
                try:call("editMessageReplyMarkup",chat_id=uid,message_id=mid,reply_markup={"inline_keyboard":[]})
                except Exception:pass
        return call(method,**kw)
    return wrapped
