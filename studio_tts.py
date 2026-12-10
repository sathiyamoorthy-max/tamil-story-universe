"""Private Indic Parler TTS endpoint, optional model environment.
Never expose publicly. Uses a built-in Tamil speaker, not cloned platform audio.
"""
import os,io,hmac,threading
from flask import Flask,request,abort,send_file
from studio_cast import description as voice_description
app=Flask(__name__)
app.config["MAX_CONTENT_LENGTH"]=8192
token=os.environ["STUDIO_TTS_TOKEN"]
if len(token)<32: raise RuntimeError("Configure a private TTS token")
lock=threading.Lock()
engine=None
def generate(text,profile="narration"):
    global engine
    import torch,soundfile as sf
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer
    if engine is None:
        device="cuda:0" if torch.cuda.is_available() else "cpu"
        name="ai4bharat/indic-parler-tts"
        model=ParlerTTSForConditionalGeneration.from_pretrained(name).to(device).eval()
        engine=(device,model,AutoTokenizer.from_pretrained(name),AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path))
    device,model,tok,desc_tok=engine
    description=voice_description(profile)
    d=desc_tok(description,return_tensors="pt").to(device)
    t=tok(text,return_tensors="pt").to(device)
    with torch.inference_mode():
        a=model.generate(input_ids=d.input_ids,attention_mask=d.attention_mask,prompt_input_ids=t.input_ids,prompt_attention_mask=t.attention_mask)
    buf=io.BytesIO();sf.write(buf,a.cpu().numpy().squeeze(),model.config.sampling_rate,format="WAV");buf.seek(0)
    return buf
@app.post("/tts")
def tts():
    if not hmac.compare_digest(request.headers.get("Authorization",""),"Bearer "+token): abort(401)
    v=request.get_json(silent=True)
    text=v.get("text") if isinstance(v,dict) else None
    if not isinstance(text,str) or not 1<=len(text)<=300: abort(400)
    profile=v.get("profile","narration")
    try: voice_description(profile)
    except (ValueError,TypeError): abort(400)
    with lock: buf=generate(text,profile)
    return send_file(buf,mimetype="audio/wav")
if __name__=="__main__":
    app.run(host=os.getenv("STUDIO_TTS_BIND","127.0.0.1"),port=8093,threaded=False)
