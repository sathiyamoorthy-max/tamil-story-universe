import hashlib,hmac,time,json
from urllib.parse import parse_qsl

def authenticate(init_data,token,now=None):
    if not token or not isinstance(init_data,str) or not 1<=len(init_data)<=12000:
        raise ValueError("Missing or oversized authentication")
    pairs=parse_qsl(init_data,keep_blank_values=True,strict_parsing=True,max_num_fields=32,errors="strict")
    if any("\n" in k+v or "\r" in k+v or "=" in k for k,v in pairs):
        raise ValueError("Invalid field boundary")
    fields=dict(pairs)
    if len(fields)!=len(pairs): raise ValueError("Duplicate fields")
    supplied=fields.pop("hash","")
    secret=hmac.new(b"WebAppData",token.encode(),hashlib.sha256).digest()
    check="\n".join(k+"="+v for k,v in sorted(fields.items()))
    expected=hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()
    if len(supplied)!=64 or not supplied.isascii() or not hmac.compare_digest(expected,supplied): raise ValueError("Invalid signature")
    now=int(time.time()) if now is None else now
    age=now-int(fields["auth_date"])
    if age< -30 or age>3600: raise ValueError("Expired login")
    profile=json.loads(fields["user"])
    user=profile.get("id") if isinstance(profile,dict) else None
    if type(user)!=int or not 0<user<2**52: raise ValueError("Invalid user")
    return user
