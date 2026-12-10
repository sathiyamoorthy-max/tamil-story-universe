import hashlib,hmac,time,json
from urllib.parse import parse_qsl

def authenticate(init_data,token,now=None):
    if not token or not init_data: raise ValueError("Missing authentication")
    pairs=parse_qsl(init_data,keep_blank_values=True,strict_parsing=True)
    fields=dict(pairs)
    if len(fields)!=len(pairs): raise ValueError("Duplicate fields")
    supplied=fields.pop("hash","")
    secret=hmac.new(b"WebAppData",token.encode(),hashlib.sha256).digest()
    check="\n".join(k+"="+v for k,v in sorted(fields.items()))
    expected=hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,supplied): raise ValueError("Invalid signature")
    now=int(time.time()) if now is None else now
    age=now-int(fields["auth_date"])
    if age< -30 or age>3600: raise ValueError("Expired login")
    user=json.loads(fields["user"])["id"]
    if type(user)!=int or user<=0: raise ValueError("Invalid user")
    return user
