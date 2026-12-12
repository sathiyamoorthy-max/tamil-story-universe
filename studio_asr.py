"""Private Tamil speech-to-text endpoint using optional faster-whisper runtime."""
import os,hmac,tempfile,threading
from flask import Flask,request,abort
app=Flask(__name__)
app.config["MAX_CONTENT_LENGTH"]=32*1024*1024
token=os.environ["STUDIO_ASR_TOKEN"]
if len(token)<32: raise RuntimeError("Configure a private ASR token")
lock=threading.Lock()
model=None
@app.post("/transcribe")
def transcribe():
    global model
    if not hmac.compare_digest(request.headers.get("Authorization",""),"Bearer "+token): abort(401)
    if request.mimetype!="audio/mpeg": abort(415)
    with lock,tempfile.NamedTemporaryFile(suffix=".mp3") as f:
        data=request.get_data()
        if len(data)<128: abort(400)
        f.write(data);f.flush()
        if model is None:
            from faster_whisper import WhisperModel
            device=os.getenv("ASR_DEVICE","cpu")
            model=WhisperModel(os.getenv("ASR_MODEL","small"),device=device,compute_type="int8" if device=="cpu" else "float16")
        segments,info=model.transcribe(f.name,language="ta",vad_filter=True,beam_size=5)
        cues=[{"start":s.start,"end":s.end,"text":s.text.strip()} for s in segments if s.text.strip()]
        return {"text":" ".join(x["text"] for x in cues),"segments":cues}
if __name__=="__main__":
    app.run(host=os.getenv("STUDIO_ASR_BIND","127.0.0.1"),port=8094,threaded=False)
