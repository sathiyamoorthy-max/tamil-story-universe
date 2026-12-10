"""Unattended release requires explicit per-series permission and two passing QA reports."""
def eligible(meta,state,series,enabled):
    if not enabled or meta.get("original") is not True or not str(meta.get("story_id","")).startswith("own-"): return False
    if state.get("status")!="review": return False
    if state.get("qa",{}).get("passed") is not True or state.get("continuity",{}).get("passed") is not True: return False
    return any(isinstance(s,dict) and s.get("title")==meta.get("title") and s.get("enabled") is True and s.get("original_rights_confirmed") is True and s.get("auto_publish_approved") is True and s.get("bible")==meta.get("bible") for s in series)
