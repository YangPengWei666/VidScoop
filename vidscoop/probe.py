"""ffmpeg availability checks and media probing."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from ._ffmpeg import VidScoopError, _run

def require_ffmpeg() -> None:
    missing = [t for t in ("ffmpeg", "ffprobe") if not shutil.which(t)]
    if missing:
        raise VidScoopError(
            f"missing {' and '.join(missing)} on PATH; install ffmpeg first "
            "(macOS: brew install ffmpeg · Windows: winget install Gyan.FFmpeg "
            "· Debian/Ubuntu: sudo apt install ffmpeg)")


def doctor() -> dict:
    """Report ffmpeg/ffprobe presence and first version line."""
    out = {}
    for tool in ("ffmpeg", "ffprobe"):
        exe = shutil.which(tool)
        if not exe:
            out[tool] = None
            continue
        r = _run([exe, "-version"])
        out[tool] = (r.stdout or r.stderr).splitlines()[0] if (r.stdout or r.stderr) else exe
    return out


def probe(path: str | Path) -> dict:
    """Return normalized media info from ffprobe."""
    require_ffmpeg()
    if not Path(path).exists():
        raise VidScoopError(f"file not found: {path}")
    out = _run([
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ])
    if out.returncode != 0:
        raise VidScoopError(f"ffprobe could not read {path} (corrupt or unsupported file?): {out.stderr.strip()[:300]}")
    data = json.loads(out.stdout)
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    fps = 0.0
    rate = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
    try:
        num, den = rate.split("/")
        fps = float(num) / float(den) if float(den) else 0.0
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    return {
        "path": str(path),
        "duration": float(data.get("format", {}).get("duration") or video.get("duration") or 0),
        "width": video.get("width"),
        "height": video.get("height"),
        "fps": round(fps, 3),
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name"),
        "has_audio": bool(audio),
    }
