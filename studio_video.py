"""Private CPU rendering of owned or licensed stills with reviewed Studio narration."""
import argparse
import json
import math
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
        prepared.append((image, min(end, seconds) - start))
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
    image_hashes = [file_digest(image) for image, _ in prepared]
    subtitle_hash = file_digest(subtitles) if subtitles else None
    with tempfile.TemporaryDirectory(dir=job, prefix=".render-") as directory:
        work = Path(directory)
        if subtitles:
            # Keep customer or operator filenames out of the FFmpeg filter expression.
            (work / "captions.srt").write_text(subtitles.read_text(encoding="utf-8"))
        image_filter = (f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1")
        for index, (image, length) in enumerate(prepared):
            ffmpeg(["-loop", "1", "-framerate", "25", "-protocol_whitelist", "file",
                    "-f", "image2", "-pattern_type", "none", "-c:v", "mjpeg" if image.suffix.lower() != ".png" else "png",
                    "-i", str(image), "-vf", image_filter, "-t", str(length), "-an",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", f"scene-{index:03}.mp4"], work)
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
    args = parser.parse_args()
    job = find_job(args.story_id, args.episode)
    if args.manifest.stat().st_size > 128 * 1024:
        parser.error("Scene manifest exceeds 128 KiB")
    with lock(job / ".job.lock") as acquired:
        if not acquired:
            parser.error("Studio episode is busy")
        print(render(job, json.loads(args.manifest.read_text()), ROOT / "licensed_images", args.aspect))
