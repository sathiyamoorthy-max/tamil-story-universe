"""Optional authenticated manifests from a pre-authorized publisher."""
import hashlib,hmac,json,re

def canonical(manifest):
    return json.dumps({k:v for k,v in manifest.items() if k!="signature"},sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")

def verify_manifest(manifest,key,required=True):
    if not isinstance(manifest,dict): raise ValueError("Invalid manifest")
    if not required and not key: return
    if not key or len(key)<32: raise ValueError("Configure a publisher key of at least 32 characters")
    signature=manifest.get("signature")
    if not isinstance(signature,str) or not re.fullmatch("[a-f0-9]{64}",signature): raise ValueError("Manifest signature missing")
    expected=hmac.new(key.encode(),canonical(manifest),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature,expected): raise ValueError("Manifest authentication failed")
