"""Optional keyword-based sound cues, only from a rights-cleared local library."""
import hashlib,json,math,subprocess
from pathlib import Path

def load_rules(root):
    root=Path(root).resolve()
    rules=json.loads((root/"rules.json").read_text())
    if not isinstance(rules,list) or len(rules)>30: raise ValueError("Invalid sound rules")
    checked=[]
    for r in rules:
        if not isinstance(r,dict) or r.get("rights_confirmed") is not True: raise ValueError("Sound rights not confirmed")
        keyword=r.get("keyword");file=r.get("file");gain=r.get("gain",.08)
        if not isinstance(keyword,str) or not 2<=len(keyword.strip())<=80 or not isinstance(file,str): raise ValueError("Invalid sound rule")
        if type(gain) not in (int,float) or not math.isfinite(gain) or not .01<=gain<=.15: raise ValueError("Invalid sound gain")
        path=(root/file).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size>20*1024*1024: raise ValueError("Invalid licensed sound file")
        with path.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
        checked.append({"keyword":keyword.strip().casefold(),"path":str(path),"gain":gain,"digest":digest})
    return checked

def cues(pieces,durations,rules,speed):
    if len(pieces)!=len(durations) or not math.isfinite(speed) or not .75<=speed<=1.5: raise ValueError("Invalid cue timing")
    position=0.;used=set();out=[]
    for (_,text),duration in zip(pieces,durations):
        if not math.isfinite(duration) or duration<=0: raise ValueError("Invalid chunk duration")
        if len(out)<8 and position>=2 and (not out or position-out[-1]["at"]>=12):
            for i,r in enumerate(rules):
                if i not in used and r["keyword"] in text.casefold():
                    out.append(dict(r,at=position));used.add(i);break
        position+=duration/speed
    return out

def duration(path):
    return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)],text=True,timeout=30))

def mix(narration,output,cue_list):
    if not cue_list or len(cue_list)>8: raise ValueError("Invalid cue count")
    args=["ffmpeg","-nostdin","-v","error","-xerror","-y","-i",str(narration)]
    filters=["[0:a]aresample=44100,aformat=channel_layouts=stereo[voice]"];labels=["[voice]"]
    for i,c in enumerate(cue_list,1):
        args.extend(["-i",c["path"]])
        delay=round(c["at"]*1000)
        if not 0<=delay<=1800000 or not .01<=c["gain"]<=.15: raise ValueError("Invalid cue")
        filters.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,atrim=duration=2.5,asetpts=PTS-STARTPTS,volume={c['gain']},adelay={delay}:all=1[s{i}]")
        labels.append(f"[s{i}]")
    filters.append("".join(labels)+f"amix=inputs={len(labels)}:duration=first:normalize=0,alimiter=limit=0.85:level=0[out]")
    args.extend(["-filter_complex",";".join(filters),"-map","[out]","-c:a","libmp3lame","-b:a","96k",str(output)])
    subprocess.run(args,check=True,timeout=900)
