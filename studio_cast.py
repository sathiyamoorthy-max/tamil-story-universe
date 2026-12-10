"""Preserve the original Tamil text while choosing stock narrator styles.
Jaya and Kavitha are documented Indic Parler Tamil voices. No voice cloning.
"""
import re
VOICES={"narration":("Jaya","calm expressive narration"),"dialogue":("Kavitha","natural conversation"),
        "question":("Kavitha","curious conversation"),"urgent":("Kavitha","animated urgent conversation")}
def description(profile):
    if profile not in VOICES: raise ValueError("Unknown voice profile")
    speaker,style=VOICES[profile]
    return f"{speaker}'s voice delivers {style} in Tamil, at a moderate pace, with very clear audio and no background noise."
def split_text(text,limit=240):
    parts=[];current=""
    for word in text.split():
        if len(word)>limit: raise ValueError("Overlong word")
        if current and len(current)+len(word)+1>limit:
            parts.append(current);current=""
        current=(current+" "+word).strip()
    if current: parts.append(current)
    return parts
def plan(text,enabled=False):
    if not enabled: return [("narration",part) for part in split_text(text)]
    # Only explicit paired quotes are treated as dialogue. No gender guessing.
    segments=re.split(r'(“[^”]+”|"[^"\n]+")',text)
    output=[]
    for i,seg in enumerate(segments):
        if not seg.strip(): continue
        profile="narration"
        if i%2:
            line=seg.rstrip('”" \n')
            profile="question" if line.endswith("?") else "urgent" if line.endswith("!") else "dialogue"
        output.extend((profile,p) for p in split_text(seg))
    # Punctuation and text must remain intact modulo whitespace.
    if re.sub(r"\s+","","".join(x[1] for x in output))!=re.sub(r"\s+","",text):
        raise ValueError("Voice plan changed script")
    return output
