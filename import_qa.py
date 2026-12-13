"""Optional transcript check of authorized audio against publisher-signed reference text."""
import json,os,urllib.request
from pathlib import Path
from studio_qa import compare
def verify_transcript(audio,manifest,transcribe=None):
    reference=manifest.get("reference_text")
    if not isinstance(reference,str) or not 200<=len(reference)<=50000:
        raise ValueError("Signed reference text missing or invalid")
    if transcribe is None: transcribe=request_transcript
    result=compare(reference,transcribe(audio),float(os.getenv("IMPORT_QA_THRESHOLD",".85")))
    if not result["passed"]: raise ValueError("Audio transcript differs from signed reference")
    return result
def request_transcript(audio):
    path=Path(audio)
    if path.stat().st_size>32*1024*1024: raise ValueError("Audio exceeds ASR size limit")
    url=os.environ["STUDIO_ASR_URL"];token=os.environ["STUDIO_ASR_TOKEN"]
    if len(token)<32: raise ValueError("Invalid ASR token")
    req=urllib.request.Request(url,path.read_bytes(),headers={"Content-Type":"audio/mpeg","Authorization":"Bearer "+token})
    from studio import NoRedirect
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=900) as r:
        data=r.read(1024*1024+1)
    if len(data)>1024*1024: raise ValueError("ASR response exceeds limit")
    text=json.loads(data)["text"]
    if not isinstance(text,str): raise ValueError("Invalid ASR response")
    return text
