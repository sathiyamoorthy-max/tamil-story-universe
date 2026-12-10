"""Transcript-based narration QA: an approximate, fail-closed comparison."""
import re,unicodedata,difflib
def normalize(text):
    text=unicodedata.normalize("NFC",text).casefold()
    return " ".join("".join(c if unicodedata.category(c)[0] in ("L","M","N") else " " for c in text).split())
def compare(expected,observed,threshold=.85):
    if not .75<=threshold<=1: raise ValueError("Invalid QA threshold")
    a=normalize(expected); b=normalize(observed)
    if not a or not b or len(a)>50000 or len(b)>50000: return {"passed":False,"similarity":0,"length_ratio":0}
    ratio=len(b)/len(a)
    # Character-level comparison preserves Tamil combining marks.
    similarity=difflib.SequenceMatcher(None,a,b,autojunk=False).ratio()
    return {"passed":similarity>=threshold and .85<=ratio<=1.15,"similarity":round(similarity,4),"length_ratio":round(ratio,4)}
