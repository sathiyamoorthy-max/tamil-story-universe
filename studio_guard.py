"""Bind every generated audio artifact to exact script and rendering configuration."""
import json,hashlib
def render_identity(script,config):
    payload=json.dumps({"script":script,"config":config},ensure_ascii=False,sort_keys=True,separators=(",",":"))
    return hashlib.sha256(payload.encode()).hexdigest()
def check_render_identity(job,identity):
    marker=job/"render_identity"
    if marker.exists():
        if marker.read_text()!=identity: raise ValueError("Script or render configuration changed: clear old rendered assets first")
        return
    if (job/"audio.mp3").exists() or any(job.glob("part-*.wav")): raise ValueError("Legacy audio has no render identity: review or regenerate")
    marker.write_text(identity)
