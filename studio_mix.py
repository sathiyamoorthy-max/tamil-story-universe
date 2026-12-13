"""Mix operator-owned or licensed background music with narration."""
import os,subprocess
from pathlib import Path
def mix_music(narration,output,music_root,track,gain=.10):
    root=Path(music_root).resolve()
    music=(root/track).resolve()
    if not music.is_relative_to(root) or not music.is_file(): raise ValueError("Invalid licensed track")
    if not .02<=gain<=.20: raise ValueError("Music gain outside speech-safe range")
    filters=("[0:a]aformat=channel_layouts=stereo,asplit=2[voice][key];"
             f"[1:a]volume={gain},aformat=channel_layouts=stereo[bg];"
             "[bg][key]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=280[ducked];"
             "[voice][ducked]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.85[out]")
    subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-y","-i",str(narration),"-stream_loop","-1","-i",str(music),"-filter_complex",filters,"-map","[out]","-c:a","libmp3lame","-b:a","96k",str(output)],check=True,timeout=900)
