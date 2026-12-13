"""Private storyboard jobs. A render must name previously reviewed assets."""
import argparse
import hashlib
import json
import time
from pathlib import Path

from studio import ROOT, atomic, find_job
from studio_jobs import lock, file_digest


def illustration(job, scene, style):
    snapshot=job/"universe.json"
    facts=json.loads(snapshot.read_text())["facts"]["characters"]
    names=scene["characters"]
    if not isinstance(names,list) or not names or not all(n in facts for n in names):
        raise ValueError("Use established characters")
    brief="; ".join(name+" — "+facts[name] for name in sorted(names))
    identity=style+" | "+brief
    seed=int(hashlib.sha256(identity.encode()).hexdigest()[:8],16)
    return identity+" | "+scene["direction"],seed


def submit(job, manifest):
    if not isinstance(manifest,dict) or not manifest.get("rights_reference") or manifest.get("operation") not in ("illustrate","render"):
        raise ValueError("Choose operation and record rights")
    if not 1<=len(manifest["scenes"])<=60:raise ValueError("Invalid scene count")
    with lock(job/".job.lock") as acquired:
        if not acquired or (job/"pending.json").exists():raise ValueError("Busy storyboard")
        payload={"config":manifest,"audio":file_digest(job/"audio.mp3"),"queued":time.time_ns()}
        atomic(job/"pending.json",json.dumps(payload).encode())


def process(job):
    import studio_image,studio_video
    pending=job/"pending.json"
    payload=json.loads(pending.read_text())
    cfg=payload["config"]
    if file_digest(job/"audio.mp3")!=payload["audio"]:raise ValueError("Narration changed")
    aspect=cfg["aspect"]
    if cfg["operation"]=="illustrate":
        for scene in cfg["scenes"]:
            prompt,seed=illustration(job,scene,cfg["style"])
            studio_image.generate(scene["name"],prompt,aspect,cfg["rights_reference"],seed)
    else:
        if cfg.get("images_reviewed") is not True:raise ValueError("Review all images")
        studio_video.render(job,cfg,ROOT/"licensed_images",aspect)
        if "clip" in cfg:
            if aspect!="9:16":raise ValueError("Vertical clip only")
            studio_video.clip(job,*cfg["clip"])
    pending.rename(job/f"completed-{payload['queued']}.json")


def poll():
    for pending in sorted(ROOT.glob("own-*/*/pending.json")):
        job=pending.parent
        with lock(job/".job.lock") as acquired:
            if not acquired or not pending.exists():continue
            try:process(job)
            except Exception as exc:
                pending.rename(job/f"held-{time.time_ns()}-{type(exc).__name__}.json")
            return


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("series")
    parser.add_argument("episode",type=int)
    parser.add_argument("manifest",type=Path)
    args=parser.parse_args()
    if args.manifest.stat().st_size>131072:parser.error("Manifest too large")
    submit(find_job(args.series,args.episode),json.loads(args.manifest.read_text()))
