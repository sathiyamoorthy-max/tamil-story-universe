"""Optional private Stable Diffusion WebUI API adapter for original story artwork."""
import argparse
import base64
import binascii
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

from studio import ROOT, atomic, post
from studio_jobs import file_digest, lock

SIZES = {"1:1": (768, 768), "16:9": (1024, 576), "9:16": (576, 1024)}


def generate(name, prompt, aspect, reference, seed=-1):
    if os.getenv("STUDIO_IMAGE_ENABLED") != "true":
        raise ValueError("Studio image provider is disabled")
    model = os.getenv("STUDIO_IMAGE_MODEL", "")
    endpoint = os.getenv("STUDIO_IMAGE_URL", "")
    url = urlsplit(endpoint)
    if (not model or url.scheme not in ("http", "https") or not url.hostname or url.username or url.password
        or url.query or url.fragment or not 1 <= len(model) <= 180):
        raise ValueError("Configure the private image adapter and checkpoint label")
    if (not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name) or aspect not in SIZES
        or not 1 <= len(prompt.strip()) <= 2000 or not 1 <= len(reference.strip()) <= 240
        or type(seed) is not int or not -1 <= seed <= 2**32 - 1):
        raise ValueError("Invalid image name, prompt, aspect, rights or seed")
    width, height = SIZES[aspect]
    root = ROOT / "licensed_images"
    root.mkdir(parents=True, exist_ok=True)
    from operations import reserve_work
    reserve_work(ROOT,"image",name)
    artwork = root / (name + ".png")
    receipt = root / (name + ".json")
    with lock(root / ("." + name + ".lock")) as acquired:
        if not acquired or artwork.exists() or receipt.exists():
            raise ValueError("Artwork name already in use")
        body = {"prompt": prompt, "width": width, "height": height, "steps": 24, "seed": seed,
                "batch_size": 1, "n_iter": 1, "do_not_save_samples": True, "do_not_save_grid": True,
                "override_settings": {"sd_model_checkpoint": model}}
        raw = post(endpoint.rstrip("/") + "/sdapi/v1/txt2img", body, os.getenv("STUDIO_IMAGE_TOKEN", ""),
                   timeout=600, cap=8 * 1024 * 1024)
        result = json.loads(raw)
        try:
            encoded, = result["images"]
            data = base64.b64decode(encoded, validate=True)
            details = json.loads(result["info"])
        except (TypeError, KeyError, ValueError, binascii.Error):
            raise ValueError("Invalid image provider response") from None
        if data[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" or len(data) < 33 or struct.unpack(">II", data[16:24]) != (width, height):
            raise ValueError("Image must be a PNG at the requested dimensions")
        with tempfile.NamedTemporaryFile(dir=root, suffix=".png") as candidate:
            candidate.write(data)
            candidate.flush()
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-abort_on", "empty_output_stream",
                            "-protocol_whitelist", "file", "-f", "png_pipe", "-i", candidate.name,
                            "-frames:v", "1", "-f", "null", "-"], timeout=30, check=True, capture_output=True)
        atomic(artwork, data)
        record = {"file": artwork.name, "sha256": file_digest(artwork), "prompt": prompt, "aspect": aspect,
                  "requested_seed": seed, "provider_seed": details.get("seed"), "checkpoint": model,
                  "provider_model_hash": details.get("sd_model_hash"), "created": int(time.time()),
                  "rights_reference": reference, "reviewed": False}
        atomic(receipt, json.dumps(record, ensure_ascii=False, indent=2).encode())
        return artwork


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("prompt_file", type=Path)
    parser.add_argument("--aspect", choices=SIZES, default="1:1")
    parser.add_argument("--rights-reference", required=True)
    parser.add_argument("--seed", type=int, default=-1)
    args = parser.parse_args()
    if args.prompt_file.stat().st_size > 8192:
        parser.error("Prompt file exceeds 8 KiB")
    print(generate(args.name, args.prompt_file.read_text(), args.aspect, args.rights_reference, args.seed))
