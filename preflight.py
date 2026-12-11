"""Report setup readiness without displaying secrets."""
import os,shutil,json
from urllib.parse import urlsplit
def checks(env):
    def yes(key): return env.get(key,"false").lower()=="true"
    def length(key,n=32): return len(env.get(key,""))>=n
    try:url=urlsplit(env.get("MINIAPP_URL",""));https=url.scheme=="https" and bool(url.hostname) and not url.username and not url.password
    except ValueError:https=False
    owner=env.get("OWNER_TELEGRAM_ID") or env.get("ADMIN_TELEGRAM_ID","")
    return {
        "web_secret":length("APP_SECRET"),
        "telegram_token_present":bool(env.get("TELEGRAM_BOT_TOKEN")),
        "telegram_https_url":bool(https),
        "chat_only_mode":not https,
        "owner_id_present":owner.isdigit() and int(owner)>0,
        "admin_id_present":env.get("ADMIN_TELEGRAM_ID","").isdigit(),
        "payment_enabled":yes("LIVE_PAYMENTS_ENABLED"),
        "source_signed_key_ready":length("SOURCE_MANIFEST_KEY"),
        "studio_enabled":yes("STUDIO_ENABLED"),
        "studio_llm_model_present":bool(env.get("STUDIO_LLM_MODEL")),
        "studio_tts_ready":bool(env.get("STUDIO_TTS_URL")) and length("STUDIO_TTS_TOKEN"),
        "studio_asr_ready":bool(env.get("STUDIO_ASR_URL")) and length("STUDIO_ASR_TOKEN"),
        "ffmpeg_present":bool(shutil.which("ffmpeg"))
    }
if __name__=="__main__": print(json.dumps(checks(os.environ),indent=2))
