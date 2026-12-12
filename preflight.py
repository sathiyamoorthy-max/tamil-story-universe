"""Report setup readiness without displaying secrets."""
import os,shutil,json
from urllib.parse import urlsplit
def checks(env):
    def yes(key): return env.get(key,"false").lower()=="true"
    def length(key,n=32): return len(env.get(key,""))>=n
    try:url=urlsplit(env.get("MINIAPP_URL",""));https=url.scheme=="https" and bool(url.hostname) and not url.username and not url.password
    except ValueError:https=False
    owner=env.get("OWNER_TELEGRAM_ID") or env.get("ADMIN_TELEGRAM_ID","")
    import campaigns,manual_upi
    try:
        keys=json.loads(env.get("BRIDGE_KEYS_JSON","{}"))
        signed=isinstance(keys,dict) and bool(keys) and all(isinstance(k,str) and len(k)>=32 for k in keys.values())
    except (ValueError,TypeError):signed=False
    return {
        "website_separate_host":bool(env.get("WEBSITE_HOST")) and env.get("WEBSITE_HOST")!=urlsplit(env.get("MINIAPP_URL","") if https else "").hostname,
        "website_signup_ready":yes("EMAIL_LOGIN_ENABLED") and length("EMAIL_OTP_KEY") and all(env.get(k) for k in ("SMTP_FROM","SMTP_USERNAME","SMTP_PASSWORD","SMTP_HOST")),
        "manual_upi_configured":manual_upi.configured(env),
        "web_payment_enabled":yes("WEB_CHECKOUT_ENABLED"),
        "web_payment_credentials":length("RAZORPAY_WEBHOOK_SECRET") and bool(env.get("RAZORPAY_KEY_ID") and env.get("RAZORPAY_KEY_SECRET")),
        "bridge_settings":bool(signed and env.get("LOCAL_BOT_API_URL") and env.get("LOCAL_BOT_MEDIA_ROOT") and env.get("BRIDGE_ROOT")),
        "campaign_credentials":{p:campaigns.ready(p,env) for p in campaigns.PLATFORMS},
        "ffprobe_present":bool(shutil.which("ffprobe")),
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
