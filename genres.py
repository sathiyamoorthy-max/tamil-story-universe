"""Conservative metadata-only genre suggestions. Unknown when evidence is sparse."""
import re,unicodedata
TERMS={
    "Fantasy":("magic","magical","dragon","fantasy","சூனியம்","மந்திரம்","மாய உலகம்","டிராகன்"),
    "Action":("combat","martial arts","battle","action","போர்","சண்டை","வீரன்"),
    "Romance":("romance","love story"," காதல்","காதல் கதை","திருமணம்","romantic"),
    "Horror":("horror","ghost","haunted","பேய்","திகில்","ஆவி"),
    "Mystery":("mystery","detective","investigation","கொலை மர்மம்","துப்பறியும்","மர்மம்"),
    "Adventure":("adventure","expedition","quest","சாகசம்","பயணம்"),
    "Comedy":("comedy","humour","humor","நகைச்சுவை","காமெடி"),
    "Drama":("family drama","social drama","குடும்ப நாடகம்","குடும்பப் பிரச்சனை"),
}
def classify(description):
    if not isinstance(description,str) or not 20<=len(description)<=20000: return None
    text=unicodedata.normalize("NFC",description).casefold()
    scores={}
    for genre,terms in TERMS.items():
        score=sum(bool(re.search(r"(?<!\w)"+re.escape(term.strip())+r"(?!\w)",text)) if term.isascii() else term.strip() in text for term in terms)
        scores[genre]=score
    best=max(scores.values())
    winners=[g for g,n in scores.items() if n==best]
    return winners[0] if best>=2 and len(winners)==1 else None
