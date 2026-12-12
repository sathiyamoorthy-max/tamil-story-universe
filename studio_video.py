"""Private CPU rendering of owned or licensed stills with reviewed Studio narration."""
import argparse
import json
import math
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

from studio_jobs import file_digest, lock, matches

SIZES = {"16:9": (1280, 720), "9:16": (720, 1280)}
IMAGE_DEMUXERS = {".jpg": "mjpeg", ".jpeg": "mjpeg", ".png": "png_pipe"}


def duration(path):
    value = subprocess.check_output(
        ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_entries",
         "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        text=True, timeout=30,
    )
    return float(value)


def aligned(segments):
    def stamp(seconds):
        whole,ms=divmod(round(seconds*1000),1000)
        mins,sec=divmod(whole,60)
        return f"{mins//60:02}:{mins%60:02}:{sec:02},{ms:03}"
    blocks=[]
    last=0
    for i,seg in enumerate(segments,1):
        start,end=seg["start"],seg["end"]
        text=" ".join(seg["text"].split())
        if not text or not last<=start<end<=7201 or i>10000:
            raise ValueError("Invalid ASR timing")
        blocks.append(f"{i}\n{stamp(start)} --> {stamp(end)}\n{text}\n")
        last=end
    return "\n".join(blocks)


def clip(job,start,length):
    """Extract an independently verified vertical promo from a full render."""
    from studio import atomic
    source=job/"video-9x16.mp4"
    record=json.loads(source.with_suffix(".json").read_text())
    if (file_digest(source)!=record["sha256"] or file_digest(job/"audio.mp3")!=record["audio_sha256"]
            or not 0<=start or not 1<=length<=60 or start+length>duration(source)):
        raise ValueError("Invalid vertical clip or changed video")
    target=job/"clips-9x16.mp4"
    with tempfile.TemporaryDirectory(dir=job) as tmp:
        ffmpeg(["-ss",str(start),"-i",str(source.resolve()),"-t",str(length),"-map","0:v","-map","0:a",
                "-c:v","libx264","-preset","veryfast","-c:a","aac","-movflags","+faststart","clip.mp4"],tmp)
        result=Path(tmp)/"clip.mp4"
        verify(result,720,1280,length)
        os.replace(result,target)
    atomic(target.with_suffix(".json"),json.dumps({"source":record["sha256"],"start":start,
            "length":length,"sha256":file_digest(target),"reviewed":False}).encode())
    return target


def render(job, manifest, assets, aspect):
    from studio import atomic
    if aspect not in SIZES or not isinstance(manifest, dict):
        raise ValueError("Choose 16:9 or 9:16 and provide a scene manifest")
    if not isinstance(manifest.get("rights_reference"), str) or not 1 <= len(manifest["rights_reference"].strip()) <= 240:
        raise ValueError("Record rights for the scene images and subtitle text")
    source = job / "audio.mp3"
    state = json.loads((job / "state.json").read_text())
    if state["status"] == "review":
        if not matches(job, state):
            raise ValueError("Reviewed Studio audio or script changed")
    elif state["status"] != "published" or not (job / "approved.audio.sha256").is_file() or file_digest(source) != (job / "approved.audio.sha256").read_text():
        raise ValueError("Studio narration needs a current review receipt")
    seconds = duration(source)
    if not math.isfinite(seconds) or not 0.5 <= seconds <= 7200:
        raise ValueError("Unsupported narration duration")
    from operations import reserve_work
    reserve_work(job.parent.parent,"video",str(job)+json.dumps(manifest,sort_keys=True)+aspect)
    scenes = manifest.get("scenes")
    if not isinstance(scenes, list) or not 1 <= len(scenes) <= 60:
        raise ValueError("Provide 1–60 scenes")
    prepared = []
    start = 0.0
    assets = assets.resolve()
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict) or not isinstance(scene.get("image"), str):
            raise ValueError("Scene image filename is required")
        image = asset_path(assets, scene["image"], IMAGE_DEMUXERS, 16 * 1024 * 1024)
        end = scene.get("end_seconds", seconds if index == len(scenes) - 1 else None)
        if type(end) not in (int, float) or not start + 0.25 <= end <= seconds + 0.1:
            raise ValueError("Scene end times must increase within the narration duration")
        motion=scene.get("motion","still")
        if motion not in ("still","push","pull"):raise ValueError("Invalid camera move")
        # Quantize cumulative cuts, avoiding a frame of drift per scene.
        frames=round(min(end,seconds)*25)-round(start*25)
        if frames<1:raise ValueError("Scene too short")
        prepared.append((image,frames,motion))
        start = end
    if abs(start - seconds) > 0.1:
        raise ValueError("Scene timings must cover the complete narration")

    subtitles = manifest.get("subtitles")
    if subtitles is not None:
        if not isinstance(subtitles, str):
            raise ValueError("Provide an SRT filename")
        subtitles = asset_path(assets, subtitles, {".srt"}, 1024 * 1024)
    width, height = SIZES[aspect]
    output = job / ("video-" + aspect.replace(":", "x") + ".mp4")
    image_hashes = [file_digest(image) for image, _, _ in prepared]
    subtitle_hash = file_digest(subtitles) if subtitles else None
    with tempfile.TemporaryDirectory(dir=job, prefix=".render-") as directory:
        work = Path(directory)
        if subtitles:
            # Keep customer or operator filenames out of the FFmpeg filter expression.
            (work / "captions.srt").write_text(subtitles.read_text(encoding="utf-8"))
        image_filter = (f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1")
        cache=job/".scene-cache"
        cache.mkdir(exist_ok=True)
        for index, (image, frames, motion) in enumerate(prepared):
            vf=image_filter
            if motion!="still":
                z="1+0.08*on" if motion=="push" else "1.08-0.08*on"
                vf+=f",zoompan=z='{z}/{frames}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={width}x{height}:fps=25"
            key=hashlib.sha256(f"{image_hashes[index]}-{frames}-{vf}".encode()).hexdigest()
            cached=cache/(key+".mp4")
            checksum=cached.with_suffix(".sha256")
            segment=work/f"scene-{index:03}.mp4"
            if cached.is_file() and checksum.is_file() and file_digest(cached)==checksum.read_text():
                os.link(cached,segment)
                continue
            ffmpeg(["-loop", "1", "-framerate", "25", "-protocol_whitelist", "file",
                    "-f", "image2", "-pattern_type", "none", "-c:v", "mjpeg" if image.suffix.lower() != ".png" else "png",
                    "-i", str(image), "-vf", vf, "-frames:v", str(frames), "-an",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", segment.name], work)
            os.replace(segment,cached)
            atomic(checksum,file_digest(cached).encode())
            os.link(cached,segment)
        (work / "scenes.txt").write_text("".join(f"file 'scene-{index:03}.mp4'\n" for index in range(len(prepared))))
        video_options = (["-vf", "subtitles=captions.srt:force_style='FontName=Noto Sans Tamil'",
                          "-c:v", "libx264", "-preset", "veryfast"] if subtitles else ["-c:v", "copy"])
        ffmpeg(["-f", "concat", "-safe", "1", "-i", "scenes.txt", "-protocol_whitelist", "file", "-f", "mp3", "-i",
                str(source.resolve()), "-map", "0:v:0", "-map", "1:a:0", *video_options,
                "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "output.mp4"], work)
        rendered = work / "output.mp4"
        verify(rendered, width, height, seconds)
        os.replace(rendered, output)
    report = {"file": output.name, "aspect": aspect, "seconds": seconds, "sha256": file_digest(output),
              "audio_sha256": file_digest(source), "image_sha256": image_hashes, "subtitles_sha256": subtitle_hash,
              "rights_reference": manifest["rights_reference"], "scenes": scenes,
              "renderer": subprocess.check_output(["ffmpeg", "-version"], text=True, timeout=10).splitlines()[0]}
    atomic(job / (output.stem + ".json"), json.dumps(report, ensure_ascii=False, indent=2).encode())
    return output


def asset_path(root, name, extensions, maximum):
    path = (root / name).resolve()
    if (Path(name).is_absolute() or not path.is_relative_to(root) or path.suffix.lower() not in extensions
        or not path.is_file() or not 0 < path.stat().st_size <= maximum):
        raise ValueError("Choose a supported, bounded asset inside the licensed image directory")
    return path


def ffmpeg(arguments, cwd):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-filter_threads", "2",
                    "-threads", "2", "-y", *arguments], cwd=cwd, check=True, timeout=1800, capture_output=True)


def verify(path, width, height, seconds):
    raw = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "stream=codec_name,width,height,duration", "-of", "json", str(path)], timeout=30)
    video, audio = json.loads(raw)["streams"]
    if (video["codec_name"] != "h264" or audio["codec_name"] != "aac"
        or (video["width"], video["height"]) != (width, height)
        or any(abs(float(stream["duration"]) - seconds) > 0.25 for stream in (video, audio))):
        raise ValueError("Rendered video failed format or synchronization checks")


if __name__ == "__main__":
    from studio import ROOT, find_job
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("story_id")
    parser.add_argument("episode", type=int)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--aspect", choices=SIZES, default="16:9")
    parser.add_argument("--clip",nargs=2,type=float,metavar=("START","SECONDS"))
    args = parser.parse_args()
    job = find_job(args.story_id, args.episode)
    if args.manifest.stat().st_size > 128 * 1024:
        parser.error("Scene manifest exceeds 128 KiB")
    with lock(job / ".job.lock") as acquired:
        if not acquired:
            parser.error("Studio episode is busy")
        if args.clip and args.aspect!="9:16":parser.error("Promo clips require 9:16")
        print(render(job, json.loads(args.manifest.read_text()), ROOT / "licensed_images", args.aspect))
        if args.clip:print(clip(job,*args.clip))
