"""Preserve the original Tamil text while choosing stock narrator styles.
Jaya and Kavitha are documented Indic Parler Tamil voices. No voice cloning.
"""
import re
VOICES={"narration":("Jaya","calm expressive narration"),"dialogue":("Kavitha","natural conversation"),
        "question":("Kavitha","curious conversation"),"urgent":("Kavitha","animated urgent conversation")}
def description(profile):
    if isinstance(profile,str) and ":" in profile:
        from universe import EMOTIONS
        voice,emotion=profile.split(":",1)
        if voice not in ("male","female") or emotion not in EMOTIONS:raise ValueError("Invalid stock voice")
        import os
        speaker=os.getenv("STUDIO_TAMIL_"+voice.upper(), "Jaya" if voice=="female" else "")
        if not re.fullmatch("[A-Za-z ]{2,40}",speaker):raise ValueError("Configure verified Tamil speaker name")
        return f"{speaker}'s {voice} voice delivers {emotion} Tamil dialogue with clear speech and no background noise."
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

def pronunciation(job):
    """Optional series-local dictionary. Changes invalidate cached speech."""
    import json
    path = job.parent / "pronunciation.json"
    if not path.exists():
        return {}
    if path.is_symlink() or path.stat().st_size > 32768:
        raise ValueError("Invalid pronunciation file")
    rules = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rules, dict) or len(rules) > 250:
        raise ValueError("Expected up to 250 pronunciations")
    for word, spoken in rules.items():
        if not isinstance(spoken, str) or not 1 <= len(spoken) <= 80 or not 1 <= len(word) <= 48:
            raise ValueError("Invalid pronunciation length")
        if not all(valid_word(part) for part in [word, *spoken.split(" ")]):
            raise ValueError("Use a single word and its spoken spelling")
    return rules


def valid_word(word):
    import unicodedata
    return bool(word) and word[0].isalnum() and all(
        c.isalnum() or unicodedata.category(c).startswith("M") for c in word)


def pronounce(text, rules):
    # Python's regex word boundary splits Tamil combining marks.
    import unicodedata
    output = []
    start = 0
    for index, char in enumerate(text):
        if char.isalnum() or unicodedata.category(char).startswith("M"):
            continue
        word = text[start:index]
        output.extend((rules.get(word, word), char))
        start = index + 1
    word = text[start:]
    output.append(rules.get(word, word))
    result = "".join(output)
    if len(result) > 300:
        raise ValueError("Pronunciation exceeds the speech service limit")
    return result


def draft_captions(pieces, lengths, seconds):
    """Fit original script chunks to measured audio. Timing is approximate."""
    def stamp(ms):
        total, millis = divmod(ms, 1000)
        minutes, sec = divmod(total, 60)
        hours, minute = divmod(minutes, 60)
        return f"{hours:02}:{minute:02}:{sec:02},{millis:03}"

    total = sum(lengths)
    elapsed = start = 0
    blocks = []
    for i, ((_, text), length) in enumerate(zip(pieces, lengths, strict=True), 1):
        elapsed += length
        end = round(seconds * 1000 * elapsed / total)
        if end <= start:
            raise ValueError("Invalid subtitle timing")
        blocks.append(f"{i}\n{stamp(start)} --> {stamp(end)}\n{text}\n")
        start = end
    return "\n".join(blocks)
