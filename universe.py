"""Per-series continuity ledger. Only published chapters establish facts."""
import json
import re
import time
import hashlib
import os
from pathlib import Path

from studio_jobs import file_digest

SECTIONS=("characters","relationships","locations","rules","factions","artifacts","arcs","history","species","powers","costumes")
EMOTIONS=("calm","urgent","question","sad","fear","joy","romantic","action")


def validate(doc):
    if not isinstance(doc,dict) or len(json.dumps(doc,ensure_ascii=False))>24000:
        raise ValueError("Invalid chapter plan")
    if set(doc)-set(SECTIONS)-{"day","summary","plan","changes","cast","dialogue","pronunciation","speed","narrator"}:
        raise ValueError("Unknown plan field")
    for key in ("summary","plan"):
        if not isinstance(doc.get(key,""),str) or len(doc.get(key,""))>3000:raise ValueError("Invalid outline")
    if "day" in doc and (type(doc["day"])!=int or doc["day"]<0):raise ValueError("Invalid timeline day")
    for key in (*SECTIONS,"cast","pronunciation","changes"):
        entries=doc.get(key,{})
        if not isinstance(entries,dict) or len(entries)>250:raise ValueError("Invalid plan entries")
        for name,value in entries.items():
            if not name.strip() or len(name)>100:raise ValueError("Invalid name")
            if key=="changes":
                if not isinstance(value,list) or len(value)!=2 or not all(isinstance(v,str) and 0<len(v)<=800 for v in value):
                    raise ValueError("State changes require old and new values")
            elif not isinstance(value,str) or not 1<=len(value)<=800:raise ValueError("Invalid plan value")
            if key=="pronunciation":
                from studio_cast import valid_word
                if len(name)>48 or len(value)>80 or not all(valid_word(x) for x in [name,*value.split(" ")]):
                    raise ValueError("Use a single word and its spoken spelling")
    if type(doc.get("speed",1.3)) not in (int,float) or not .75<=doc.get("speed",1.3)<=2:
        raise ValueError("Invalid speed")
    for voice in [*doc.get("cast",{}).values(),doc.get("narrator","female")]:
        if not isinstance(voice,str) or not re.fullmatch(r"(?:male|female|custom-[A-Za-z0-9_-]{1,48})",voice):
            raise ValueError("Unknown voice")
    dialogue=doc.get("dialogue",[])
    if not isinstance(dialogue,list) or len(dialogue)>250:raise ValueError("Invalid dialogue")
    for cue in dialogue:
        if not isinstance(cue,list) or len(cue)!=2 or not isinstance(cue[0],str) or cue[1] not in EMOTIONS:
            raise ValueError("Each dialogue cue needs a character and emotion")
    return doc


def read_plan(job):
    p=job/"plan.json"
    return validate(json.loads(p.read_text())) if p.exists() else {}


def context(job,plan):
    facts={k:{} for k in (*SECTIONS,"cast")}
    day=0
    recaps=[]
    # Each chapter seal covers a compact cumulative snapshot. No model rewrites prior chapters.
    prev=job.parent/str(int(job.name)-1)
    if (prev/"approved").exists() and (prev/"canon.sha256").exists():
        path=prev/"universe.json"
        if file_digest(path)!=(prev/"canon.sha256").read_text():
            raise ValueError("Approved universe changed")
        saved=json.loads(path.read_text())
        # Extend old snapshots in memory only. Preserve every sealed file.
        facts.update(saved["facts"])
        day=saved["day"]
        recaps=saved["recaps"]
    if plan.get("day",day)<day:raise ValueError("Timeline moved backwards")
    for section,known in facts.items():
        for key,value in plan.get(section,{}).items():
            if key in known and known[key]!=value:raise ValueError("Conflicting established fact: "+key)
            known[key]=value
    for key,(old,new) in plan.get("changes",{}).items():
        section,_,name=key.partition("/")
        if section not in ("characters","relationships","arcs","locations","factions","artifacts","powers","costumes") or facts[section].get(name)!=old:
            raise ValueError("Unknown or stale character or world state")
        facts[section][name]=new
    for name,_ in plan.get("dialogue",[]):
        if name not in facts["cast"] or name not in facts["characters"]:
            raise ValueError("Missing cast or character: "+name)
    if len(json.dumps(facts,ensure_ascii=False))>32000:raise ValueError("Compact universe facts before continuing")
    return {"facts":facts,"day":plan.get("day",day),"recaps":recaps,"plan":plan.get("plan","")}


def save(job,plan):
    from studio import atomic
    from studio_jobs import lock
    with lock(job/".job.lock") as acquired:
        if not acquired or json.loads((job/"state.json").read_text())["status"]!="draft":
            raise ValueError("Edit the chapter plan in draft state")
        context(job,validate(plan))
        atomic(job/"plan.json",json.dumps(plan,ensure_ascii=False).encode())


def consent(voice):
    if not voice.startswith("custom-"):return None
    if os.getenv("STUDIO_CUSTOM_ENABLED")!="true":raise ValueError("Custom voices disabled")
    registry=json.loads(Path(os.environ["STUDIO_CONSENT_REGISTRY"]).read_text())
    entry=registry.get(voice,{})
    if (entry.get("approved") is not True or entry.get("revoked") is not False or
            not all(isinstance(entry.get(k),str) and entry[k].strip() for k in ("owner","consent_reference","model_revision"))
            or entry.get("commercial_narration") is not True or type(entry.get("expires"))!=int or entry["expires"]<=time.time()):
        raise ValueError("Missing, expired or revoked voice consent")
    return hashlib.sha256(json.dumps(entry,sort_keys=True).encode()).hexdigest()


def voices(plan,ctx):
    used={ctx["facts"]["cast"][name] for name,_ in plan.get("dialogue",[])}
    used.add(plan.get("narrator","female"))
    return {name:consent(name) for name in used}


def pieces(text,plan,ctx):
    from studio_cast import split_text
    cues=plan.get("dialogue",[])
    parts=re.split(r'(“[^”]+”|"[^"\n]+")',text) if cues else [text]
    if len(parts)//2!=len(cues):raise ValueError("Provide one cue per quoted dialogue")
    result=[]
    for index,part in enumerate(parts):
        if index%2:
            name,emotion=cues[index//2]
            voice=ctx["facts"]["cast"][name]
        else:
            voice,emotion=plan.get("narrator","female"),"calm"
        result.extend((voice+":"+emotion,chunk) for chunk in split_text(part))
    return result


def chapters(path):
    from studio_documents import extract
    from studio import validate_script
    text=extract(path)
    parts=re.split(r"(?im)^[ \t]*(?:chapter|அத்தியாயம்|பாகம்)[ \t]+[0-9௦-௯]+[ \t]*[:.–-]?[ \t]*(?=\n|$)",text)
    if not parts[0].strip():parts=parts[1:]
    if not parts or len(parts)>1500:raise ValueError("Unsupported chapter count")
    return [validate_script(t.strip()) for t in parts]


if __name__=="__main__":
    import argparse
    import studio
    p=argparse.ArgumentParser()
    p.add_argument("title");p.add_argument("bible",type=Path);p.add_argument("book",type=Path)
    p.add_argument("--rights",required=True);p.add_argument("--first",type=int,default=1)
    args=p.parse_args()
    for n,script in enumerate(chapters(args.book),args.first):
        print(studio.queue(args.title,args.bible.read_text(),n,script,args.rights))
