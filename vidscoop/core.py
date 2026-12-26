"""Deterministic local video analysis built on ffmpeg/ffprobe.

No API key, no network: shot detection, keyframes, subtitle alignment,
loudness and silence measurement all run on the user's machine.
"""
from __future__ import annotations

import csv
import html
import json
import math
import re
import shutil
import stat
import statistics
import subprocess
import tempfile
from bisect import bisect_right
from dataclasses import asdict, dataclass, field
from heapq import heappop, heappush
from math import gcd
from pathlib import Path


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


class VidScoopError(RuntimeError):
    """User-facing error with an actionable message."""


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


@dataclass
class Shot:
    index: int
    start: float
    end: float
    keyframe: str = ""
    keyframes: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    cut_score: float | None = None

    @property
    def duration(self) -> float:
        return round(self.end - self.start, 3)


def parse_scene_times(stderr: str) -> list[float]:
    """Extract pts_time values from ffmpeg showinfo output."""
    return [t for t, _ in parse_scene_scores(stderr)]


def parse_scene_scores(stderr: str) -> list[tuple[float, float | None]]:
    """Extract (pts_time, scene_score) pairs from showinfo+metadata output.

    Keeping raw scores (TransNetV2-style predictions) lets users re-cut
    at another threshold from shots.json without re-decoding the video.
    """
    pairs: list[tuple[float, float | None]] = []
    pending: float | None = None
    for line in stderr.splitlines():
        m = re.search(r"pts_time:([0-9]+(?:\.[0-9]+)?)", line)
        if m:
            if pending is not None and pending > 0.05:
                pairs.append((pending, None))
            pending = float(m.group(1))
            continue
        m = re.search(r"lavfi\.scene_score=([0-9.]+)", line)
        if m and pending is not None:
            if pending > 0.05:
                pairs.append((pending, round(float(m.group(1)), 4)))
            pending = None
    if pending is not None and pending > 0.05:
        pairs.append((pending, None))
    seen: dict[float, float | None] = {}
    for t, score in pairs:
        if seen.get(t) is None:
            seen[t] = score
    return sorted(seen.items())


def detect_shots(path: str | Path, duration: float, threshold: float = 0.4,
                 min_shot: float = 0.8) -> list[Shot]:
    """Detect hard cuts with ffmpeg scene selection; merge too-short shots."""
    base = ["ffmpeg", "-i", str(path),
            "-vf", f"select='gt(scene,{threshold})',metadata=print,showinfo"]
    # ffmpeg >= 7 renamed -vsync to -fps_mode; support both.
    out = _run(base + ["-fps_mode", "vfr", "-f", "null", "-"])
    if out.returncode != 0 and "fps_mode" in out.stderr:
        out = _run(base + ["-vsync", "vfr", "-f", "null", "-"])
    scored = [(t, sc) for t, sc in parse_scene_scores(out.stderr)
              if t < duration - 0.05]
    cuts = [t for t, _ in scored]
    bounds = [0.0]
    for t in cuts:
        if t - bounds[-1] >= min_shot:
            bounds.append(t)
    bounds.append(duration)
    shots = [Shot(i + 1, round(bounds[i], 3), round(bounds[i + 1], 3))
             for i in range(len(bounds) - 1)]
    kept = {round(t, 3) for t in bounds[1:-1]}
    for shot in shots[1:]:
        shot.cut_score = dict((round(t, 3), sc) for t, sc in scored).get(shot.start)
    return shots


def extract_keyframes(path: str | Path, shots: list[Shot], out_dir: Path,
                      per_shot: int = 1) -> None:
    """Extract 1 keyframe (midpoint) or up to 3 (start/mid/end) per shot."""
    per_shot = max(1, min(3, per_shot))
    frames = out_dir / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    fracs = {1: [0.5], 2: [0.25, 0.75], 3: [0.1, 0.5, 0.9]}[per_shot]
    for shot in shots:
        for j, frac in enumerate(fracs):
            t = shot.start + (shot.end - shot.start) * frac
            name = (f"shot-{shot.index:03d}.jpg" if per_shot == 1
                    else f"shot-{shot.index:03d}-{chr(97 + j)}.jpg")
            _run([
                "ffmpeg", "-y", "-ss", f"{t:.3f}", "-i", str(path),
                "-frames:v", "1", "-q:v", "3", str(frames / name),
            ])
            if (frames / name).exists():
                shot.keyframes.append(f"frames/{name}")
        if shot.keyframes:
            shot.keyframe = shot.keyframes[len(shot.keyframes) // 2]


def rhythm_stats(shots: list[Shot], duration: float) -> dict:
    """Editing-rhythm metrics: how fast the cuts come."""
    if not shots:
        return {}
    durs = [s.duration for s in shots]
    longest = max(shots, key=lambda s: s.duration)
    return {
        "shots": len(shots),
        "avg_shot_s": round(statistics.mean(durs), 2),
        "median_shot_s": round(statistics.median(durs), 2),
        "min_shot_s": min(durs),
        "max_shot_s": max(durs),
        "longest_shot": longest.index,
        "cuts_per_minute": round(len(shots) / duration * 60, 1) if duration else 0,
        "shots_under_1s": sum(1 for d in durs if d < 1.0),
        "shots_over_5s": sum(1 for d in durs if d > 5.0),
    }


# ---------- subtitles ----------

@dataclass
class Cue:
    start: float
    end: float
    text: str

    @property
    def cps(self) -> float:
        dur = max(self.end - self.start, 0.001)
        return round(len(self.text.replace(" ", "")) / dur, 1)


_SRT_TIME = re.compile(r"(\d{1,9}):([0-5]\d):([0-5]\d)[,.](\d{3})", re.ASCII)


def _srt_time(s: str) -> float | None:
    """Parse H:MM:SS,mmm (or .mmm), returning None for invalid fields.

    One to nine hour digits allow long recordings while keeping integer
    conversions bounded and adjacent milliseconds distinct in float seconds.
    """
    match = _SRT_TIME.fullmatch(s.strip())
    if not match:
        return None
    hours, minutes, seconds, millis = map(int, match.groups())
    return ((hours * 3600 + minutes * 60 + seconds) * 1000 + millis) / 1000


def _srt_timing(line: str) -> tuple[float, float] | None:
    left, arrow, right = line.partition("-->")
    if not arrow:
        return None
    start, end = _srt_time(left), _srt_time(right)
    if start is None or end is None:
        return None
    return start, end


def parse_srt(text: str) -> list[Cue]:
    """Read any string in file order, ignoring junk outside cues without raising.

    Each valid timing starts a cue, even without a blank separator. Keep empty
    cues, overlaps and nonpositive durations for subtitle_issues. A blank line
    ends the body; otherwise only a decimal index immediately before the next
    timing is discarded. Join trimmed lines literally, including tags and arrows.
    Combine surrogate pairs and replace unpaired surrogates with U+FFFD so
    captions can be written to UTF-8 reports. NUL is preserved (escaped in JSON).
    """
    if not text.isascii() and re.search(r"[\ud800-\udfff]", text):
        text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    cues = []
    timing = None
    body = []
    lines = text.removeprefix("\ufeff").splitlines()
    lines.append("")
    for raw in lines:
        line = raw.strip()
        next_timing = _srt_timing(line)
        if line and next_timing is None:
            if timing is not None:
                body.append(line)
            continue
        if timing is not None:
            if next_timing is not None and body and body[-1].isdecimal():
                body.pop()
            cues.append(Cue(*timing, " ".join(body)))
            body.clear()
        timing = next_timing
    return cues


def assign_cues(shots: list[Shot], cues: list[Cue]) -> None:
    """Assign by midpoint to non-overlapping shots, preserving cue file order."""
    shots = sorted(shots, key=lambda shot: shot.start)
    starts = [shot.start for shot in shots]
    for cue in cues:
        mid = (cue.start + cue.end) / 2
        position = bisect_right(starts, mid) - 1
        if position < 0:
            continue
        shot = shots[position]
        if mid < shot.end or (shot is shots[-1] and mid == shot.end):
            shot.lines.append(cue.text)


PRESETS = {
    # Loudness targets: broadcast/streaming are EBU R128 norms;
    # web -14 LUFS is a measured platform convention, not an official spec.
    "web": {"target_lufs": -14.0, "source": "platform convention (measured)"},
    "streaming": {"target_lufs": -18.0, "source": "EBU R128 s2"},
    "broadcast": {"target_lufs": -23.0, "source": "EBU R128-2023"},
}
PLATFORM_PRESETS = {
    "vertical": {"aspect": (9, 16), "min_resolution": (720, 1280)},
    "horizontal": {"aspect": (16, 9), "min_resolution": (1280, 720)},
    "square": {"aspect": (1, 1), "min_resolution": (1080, 1080)},
}
SUBTITLE_PROFILES = {
    # Netflix timed-text guides: EN 42 chars/line, 20 CPS adult;
    # ZH figures are consistent secondary citations, verify before
    # treating as contract. Common: 0.83-7s per cue, max 2 lines.
    "en": {"max_cps": 20.0, "max_line_chars": 42, "vertical_max_line_chars": 32,
           "source": "Netflix EN guide"},
    "zh": {"max_cps": 9.0, "max_line_chars": 32, "vertical_max_line_chars": 24,
           "source": "Netflix ZH guide (secondary)"},
}


def _cue_overlaps(cues: list[Cue]) -> dict[int, tuple[int, float]]:
    """Find one earlier file entry overlapping each cue, in O(n log n) time.

    Sweep by start time, keeping the lowest active file index atop the heap.
    Every other active cue has already overlapped a lower index, so only the
    top and the new cue need comparing. Expire entries as they reach the top.
    """
    active = []
    overlaps = {}
    for position, cue in sorted(enumerate(cues, 1), key=lambda item: item[1].start):
        if cue.end <= cue.start:
            continue
        while active and active[0][1] <= cue.start:
            heappop(active)
        if active:
            other, end = active[0]
            earlier, later = sorted((position, other))
            overlaps.setdefault(later, (earlier, min(end, cue.end) - cue.start))
        heappush(active, (position, cue.end))
    return overlaps
def _validate_platform(platform: str) -> None:
    if platform not in PLATFORM_PRESETS:
        raise VidScoopError(f"unknown platform {platform!r}, choose from {sorted(PLATFORM_PRESETS)}")


def platform_issues(info: dict, platform: str) -> list[dict]:
    """Check coded dimensions against a platform's aspect and minimum resolution.

    probe() does not expose rotation metadata, so videos rotated only for
    playback are checked in their encoded orientation, not as displayed.
    """
    _validate_platform(platform)
    width, height = info.get("width"), info.get("height")
    if not all(isinstance(value, int) and value > 0 for value in (width, height)):
        raise VidScoopError(f"{platform} requires positive integer video dimensions, "
                            f"got width={width!r}, height={height!r}")
    spec = PLATFORM_PRESETS[platform]
    aspect_width, aspect_height = spec["aspect"]
    min_width, min_height = spec["min_resolution"]
    issues = []
    actual = width * aspect_height
    expected = height * aspect_width
    if 100 * abs(actual - expected) > 2 * expected:
        divisor = gcd(width, height)
        issues.append({
            "kind": "platform_aspect", "severity": "error",
            "message": f"{platform} aspect {width // divisor}:{height // divisor} ({width}x{height}), "
                       f"expected {aspect_width}:{aspect_height} ±2%",
        })
    if width < min_width or height < min_height:
        issues.append({
            "kind": "platform_resolution", "severity": "warning",
            "message": f"{platform} resolution {width}x{height}, expected at least {min_width}x{min_height}",
        })
    return issues


def subtitle_issues(cues: list[Cue], max_cps: float = 20.0,
                    max_line_chars: int = 44) -> list[dict]:
    issues = []
    overlaps = _cue_overlaps(cues)
    prev = None
    for i, cue in enumerate(cues, 1):
        if cue.end <= cue.start:
            issues.append({"cue": i, "kind": "bad_duration", "detail": f"{cue.start:.2f}-{cue.end:.2f}"})
        if cue.cps > max_cps:
            issues.append({"cue": i, "kind": "too_fast", "detail": f"{cue.cps} cps > {max_cps}"})
        if cue.end - cue.start < 0.5:
            issues.append({"cue": i, "kind": "flash", "detail": f"{cue.end - cue.start:.2f}s"})
        elif cue.end - cue.start < 0.83:
            issues.append({"cue": i, "kind": "short_cue",
                           "detail": f"{cue.end - cue.start:.2f}s < 0.83s (Netflix min)"})
        if cue.end - cue.start > 7.0:
            issues.append({"cue": i, "kind": "long_cue",
                           "detail": f"{cue.end - cue.start:.2f}s > 7s (Netflix max)"})
        # Safe-area rough check: very long single lines overflow the
        # subtitle safe area on vertical video and get covered by UI.
        # Display width: CJK chars count double, so 44 units ~= 22 CJK
        # chars or 44 latin chars on one vertical-video subtitle line.
        width = sum(2 if ord(ch) > 0x2E7F else 1 for ch in cue.text)
        if width > max_line_chars:
            issues.append({"cue": i, "kind": "long_line",
                           "detail": f"display width {width} > {max_line_chars}, may overflow safe area"})
        if prev and cue.start < prev.start:
            issues.append({"cue": i, "kind": "out_of_order",
                           "detail": f"starts {prev.start - cue.start:.3f}s before previous start"})
        if i in overlaps:
            earlier, duration = overlaps[i]
            issues.append({"cue": i, "kind": "overlap",
                           "detail": f"overlaps cue {earlier} by {duration:.3f}s"})
        prev = cue
    return issues


# ---------- audio ----------

def measure_loudness(path: str | Path) -> dict:
    out = _run([
        "ffmpeg", "-i", str(path), "-vn",
        "-af", "loudnorm=print_format=json", "-f", "null", "-",
    ])
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", out.stderr, re.S)
    if not m:
        return {}
    raw = json.loads(m.group(0))
    return {
        "integrated_lufs": float(raw["input_i"]),
        "true_peak_dbtp": float(raw["input_tp"]),
        "loudness_range_lu": float(raw["input_lra"]),
    }


def detect_silence(path: str | Path, noise_db: float = -45.0,
                   min_silence: float = 0.6) -> list[dict]:
    out = _run([
        "ffmpeg", "-i", str(path), "-vn",
        "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}",
        "-f", "null", "-",
    ])
    gaps, start = [], None
    for line in out.stderr.splitlines():
        m = re.search(r"silence_start: ([0-9.]+)", line)
        if m:
            start = float(m.group(1))
        m = re.search(r"silence_end: ([0-9.]+) \| silence_duration: ([0-9.]+)", line)
        if m and start is not None:
            gaps.append({"start": start, "end": float(m.group(1)),
                         "duration": float(m.group(2))})
            start = None
    return gaps


def _parse_spans(stderr: str, start_key: str, end_key: str) -> list[dict]:
    spans, start = [], None
    for line in stderr.splitlines():
        m = re.search(rf"{start_key}:\s*([0-9.]+)", line)
        if m:
            start = float(m.group(1))
        m = re.search(rf"{end_key}:\s*([0-9.]+)", line)
        if m and start is not None:
            end = float(m.group(1))
            spans.append({"start": start, "end": end,
                          "duration": round(end - start, 3)})
            start = None
    return spans


def detect_black(path: str | Path, min_duration: float = 0.5) -> list[dict]:
    """Black-frame spans (broken renders, accidental black gaps)."""
    out = _run(["ffmpeg", "-i", str(path), "-an",
                "-vf", f"blackdetect=d={min_duration}:pix_th=0.10",
                "-f", "null", "-"])
    return _parse_spans(out.stderr, "black_start", "black_end")


def detect_freeze(path: str | Path, min_duration: float = 2.0) -> list[dict]:
    """Frozen-frame spans (stalled generation, duplicated frames)."""
    out = _run(["ffmpeg", "-i", str(path), "-an",
                "-vf", f"freezedetect=n=-60dB:d={min_duration}",
                "-f", "null", "-"])
    return _parse_spans(out.stderr, "freeze_start", "freeze_end")


# ---------- reports ----------

CONTACT_SHEET_MAX_SHOTS = 96


def contact_sheet_layout(n_shots: int, max_cols: int = 6) -> tuple[int, int]:
    """Lay out up to the first 96 shots. Empty grids and nonpositive caps are invalid."""
    if n_shots < 1:
        raise VidScoopError("contact sheet requires at least one keyframe")
    if max_cols < 1:
        raise VidScoopError("contact sheet requires at least one column")
    n_shots = min(n_shots, CONTACT_SHEET_MAX_SHOTS)
    cols = min(max_cols, math.isqrt(n_shots - 1) + 1)
    return cols, (n_shots + cols - 1) // cols


def _write_contact_sheet(shots: list[Shot], target: Path) -> bool:
    """Fit each keyframe into a 320x320 cell without resetting the grid on size changes."""
    shots = shots[:CONTACT_SHEET_MAX_SHOTS]
    cols, rows = contact_sheet_layout(len(shots))
    fit = ("scale=320:320:force_original_aspect_ratio=decrease:force_divisible_by=2:eval=frame,"
           "pad=320:320:(ow-iw)/2:(oh-ih)/2:eval=frame,setsar=1")
    drawtext = (r"drawtext=text='%{metadata\:label}':fontsize=w/16:fontcolor=white:"
                "x=8:y=h-th-8:box=1:boxcolor=black@0.7:boxborderw=4")
    tile = f"tile={cols}x{rows}:nb_frames={len(shots)}"
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        playlist = Path(tmp) / "frames.ffconcat"
        for labeled in (True, False):
            sheet = Path(tmp) / ("labeled.jpg" if labeled else "plain.jpg")
            with playlist.open("w", encoding="utf-8") as manifest:
                for shot in shots:
                    frame = shot.keyframes[0].replace("'", r"'\''")
                    manifest.write(f"file '../{frame}'\nduration 1\n")
                    if labeled:
                        label = f"#{shot.index} {fmt_time(shot.start)}"
                        manifest.write(f"file_packet_meta label '{label}'\n")
            filters = [fit, drawtext, tile] if labeled else [fit, tile]
            result = _run([
                "ffmpeg", "-y", "-v", "error", "-reinit_filter", "0",
                "-f", "concat", "-safe", "0", "-i", str(playlist),
                "-vf", ",".join(filters), "-frames:v", "1", "-q:v", "3", str(sheet),
            ])
            if result.returncode == 0 and sheet.is_file() and sheet.stat().st_size:
                sheet.replace(target)
                return labeled
    raise VidScoopError(f"could not create contact sheet: {result.stderr.strip()[:300]}")


def fmt_time(t: float) -> str:
    m, s = divmod(t, 60)
    return f"{int(m):02d}:{s:05.2f}"


def write_reports(info: dict, shots: list[Shot], out_dir: Path,
                  method: str = "ffmpeg-scene", threshold: float = 0.4) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    stats = rhythm_stats(shots, info["duration"])
    payload = {"media": info, "method": method, "threshold": threshold,
               "rhythm": stats,
               "shots": [asdict(s) | {"duration": s.duration} for s in shots]}
    (out_dir / "shots.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(out_dir / "shots.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["shot", "start", "end", "duration", "keyframe", "lines"])
        for s in shots:
            w.writerow([s.index, s.start, s.end, s.duration, s.keyframe, " / ".join(s.lines)])
    md = [f"# Shot breakdown: {Path(info['path']).name}", "",
          f"- Duration: {info['duration']:.2f}s · {info.get('width')}x{info.get('height')} · {info.get('fps')} fps",
          f"- Shots: {len(shots)} · avg {stats.get('avg_shot_s')}s · "
          f"median {stats.get('median_shot_s')}s · {stats.get('cuts_per_minute')} cuts/min · "
          f"longest shot #{stats.get('longest_shot')} ({stats.get('max_shot_s')}s)",
          "",
          "| # | Time | Dur | Lines |", "|---|---|---|---|"]
    for s in shots:
        md.append(f"| {s.index} | {fmt_time(s.start)}-{fmt_time(s.end)} | {s.duration}s | {' / '.join(s.lines)} |")
    (out_dir / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    cards = []
    for s in shots:
        img = (f'<img src="{html.escape(s.keyframe)}" '
               f'alt="shot {s.index} at {fmt_time(s.start)}, {s.duration}s">'
               if s.keyframe else "")
        lines = html.escape(" / ".join(s.lines))
        cards.append(
            f'<figure>{img}<figcaption>#{s.index} {fmt_time(s.start)}-{fmt_time(s.end)}'
            f' ({s.duration}s)<br>{lines}</figcaption></figure>')
    page = ("<!doctype html><html lang='en'><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Shot breakdown: {html.escape(Path(info['path']).name)}</title>"
            "<style>body{font-family:system-ui;margin:24px;background:#111;color:#f5f5f5}"
            ".grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:16px}"
            "figure{margin:0}img{width:100%;border-radius:8px}"
            "figcaption{font-size:13px;color:#d8d8d8;margin-top:6px}</style>"
            f"<header><h1>{html.escape(Path(info['path']).name)}</h1>"
            f"<p>{info['duration']:.2f}s · {len(shots)} shots · "
            f"avg {stats.get('avg_shot_s')}s/shot · {stats.get('cuts_per_minute')} cuts/min</p></header>"
            f"<main class='grid'>{''.join(cards)}</main></html>")
    (out_dir / "report.html").write_text(page, encoding="utf-8")


def _read_srt(srt: str | Path) -> list[Cue]:
    if not Path(srt).exists():
        raise VidScoopError(f"subtitle file not found: {srt}")
    return parse_srt(Path(srt).read_text(encoding="utf-8-sig"))


def analyze(path: str | Path, out_dir: str | Path, srt: str | Path | None = None,
            threshold: float = 0.4, frames_per_shot: int = 1, contact_sheet: bool = False) -> dict:
    if not 0 < threshold < 1:
        raise VidScoopError(f"--threshold must be between 0 and 1, got {threshold}")
    info = probe(path)
    if not info["duration"]:
        raise VidScoopError(f"could not determine duration of {path}")
    shots = detect_shots(path, info["duration"], threshold=threshold)
    out = Path(out_dir)
    extract_keyframes(path, shots, out, per_shot=frames_per_shot)
    if srt:
        assign_cues(shots, _read_srt(srt))
    write_reports(info, shots, out, threshold=threshold)
    result = {"media": info, "shots": len(shots),
              "rhythm": rhythm_stats(shots, info["duration"]),
              "out_dir": str(out), "contact_sheet": None}
    if contact_sheet:
        sheet = out / "contact-sheet.jpg"
        available = [shot for shot in shots if shot.keyframes]
        warnings = []
        if len(available) < len(shots):
            warnings.append(f"contact sheet skipped {len(shots) - len(available)} shot(s) without keyframes")
        try:
            labeled = _write_contact_sheet(available, sheet)
        except (VidScoopError, OSError, subprocess.SubprocessError) as exc:
            warnings.append(f"contact sheet export failed: {exc}")
        else:
            result["contact_sheet"] = str(sheet)
            if len(available) > CONTACT_SHEET_MAX_SHOTS:
                warnings.append(f"contact sheet truncated to the first {CONTACT_SHEET_MAX_SHOTS} "
                                f"of {len(available)} shots with keyframes")
            if not labeled:
                warnings.append("contact sheet exported without labels (ffmpeg drawtext or font unavailable)")
        if warnings:
            result["warnings"] = warnings
    return result


def _validate_check_options(preset: str = "web", lang: str = "en",
                            platform: str | None = None, **options) -> None:
    for name in options:
        if name not in ("srt", "target_lufs"):
            raise VidScoopError(f"check() got an unexpected keyword argument {name!r}")
    if preset not in PRESETS:
        raise VidScoopError(f"unknown preset {preset!r}, choose from {sorted(PRESETS)}")
    if lang not in SUBTITLE_PROFILES:
        raise VidScoopError(f"unknown lang {lang!r}, choose from {sorted(SUBTITLE_PROFILES)}")
    if platform is not None:
        _validate_platform(platform)


def check(path: str | Path, srt: str | Path | None = None,
          target_lufs: float | None = None, preset: str = "web",
          lang: str = "en", platform: str | None = None) -> dict:
    _validate_check_options(preset, lang, platform)
    if target_lufs is None:
        target_lufs = PRESETS[preset]["target_lufs"]
    info = probe(path)
    platform_findings = platform_issues(info, platform) if platform is not None else []
    problems: list[str] = []
    warnings: list[str] = []
    if not info["has_audio"]:
        warnings.append("no audio track (silent video?)")
    if platform is not None:
        for issue in platform_findings:
            if issue["severity"] == "error":
                problems.append(issue["message"])
            else:
                warnings.append(issue["message"])
    elif not info.get("width"):
        problems.append("no video stream found")
    elif info.get("height"):
        ratio = info["width"] / info["height"]
        if abs(ratio - 9 / 16) > 0.02 and abs(ratio - 16 / 9) > 0.02 and abs(ratio - 1) > 0.02:
            problems.append(f"unusual aspect ratio {info['width']}x{info['height']}")
    loud = measure_loudness(path) if info["has_audio"] else {}
    if loud:
        if abs(loud["integrated_lufs"] - target_lufs) > 2:
            problems.append(f"loudness {loud['integrated_lufs']} LUFS, target {target_lufs}±2 "
                            f"[{preset}: {PRESETS[preset]['source']}]")
        if loud["true_peak_dbtp"] > -1.0:
            problems.append(f"true peak {loud['true_peak_dbtp']} dBTP above -1")
    gaps = detect_silence(path) if info["has_audio"] else []
    long_gaps = [g for g in gaps if g["duration"] > 1.5 and g["start"] > 0.5]
    if long_gaps:
        problems.append(f"{len(long_gaps)} silence gap(s) over 1.5s")
    issues = []
    if srt:
        prof = SUBTITLE_PROFILES[lang]
        line_limit = "vertical_max_line_chars" if platform == "vertical" else "max_line_chars"
        issues = subtitle_issues(_read_srt(srt), max_cps=prof["max_cps"],
                                 max_line_chars=prof[line_limit])
        if issues:
            problems.append(f"{len(issues)} subtitle issue(s)")
    black = detect_black(path)
    # A black span covering nearly the whole video is a broken render;
    # short head/tail fades are normal, so only flag interior/long ones.
    bad_black = [b for b in black
                 if b["duration"] > 1.0 and b["start"] > 0.5
                 and b["end"] < info["duration"] - 0.5]
    if bad_black:
        problems.append(f"{len(bad_black)} interior black span(s) over 1s")
    freeze = detect_freeze(path)
    long_freeze = [f for f in freeze if f["duration"] > 3.0]
    if long_freeze:
        warnings.append(f"{len(long_freeze)} frozen span(s) over 3s "
                        "(stalled generation or intentional still?)")
    return {"preset": preset, "platform": platform, "lang": lang, "media": info,
            "loudness": loud, "silence_gaps": gaps, "platform_issues": platform_findings,
            "subtitle_issues": issues, "black_spans": black,
            "freeze_spans": freeze, "problems": problems,
            "warnings": warnings, "ok": not problems}


def check_batch(directory: str | Path, pattern: str = "*.mp4", recursive: bool = False,
                **check_kwargs) -> dict:
    """Check matching files in sorted order, reporting paths relative to directory.

    Skip dot-prefixed files and directories below the root. For duplicate matches,
    symlinks and hard links, the first matching path determines the name and
    neighboring same-stem .srt (unless srt is supplied explicitly). Probe all
    matched files regardless of extension: unreadable files and those without a
    video stream are errors, not failed checks. Issue counts exclude warnings.
    Invalid check options raise before discovery. No matches yield zero totals.
    """
    _validate_check_options(**check_kwargs)
    root = Path(directory)
    if not root.is_dir():
        raise VidScoopError(f"not a directory: {root}")
    if ".." in Path(pattern).parts:
        raise VidScoopError("--pattern must not traverse parent directories")
    glob = root.rglob if recursive else root.glob
    try:
        matches = sorted(glob(pattern), key=str)
    except (ValueError, NotImplementedError, OSError) as exc:
        raise VidScoopError(f"cannot match {pattern!r} in {root}: {exc}") from exc

    results = []
    seen = set()
    passed = failed = errors = 0
    for path in matches:
        relative = path.relative_to(root)
        if any(part.startswith(".") for part in relative.parts):
            continue
        name = str(relative)
        try:
            info = path.stat()
            if not stat.S_ISREG(info.st_mode):
                continue
            identity = (info.st_dev, info.st_ino) if info.st_ino else path.resolve()
            if identity in seen:
                continue
            seen.add(identity)
            options = check_kwargs.copy()
            sidecar = path.with_suffix(".srt")
            if "srt" not in options and sidecar.is_file():
                options["srt"] = sidecar
            report = check(path, **options)
            if report.get("media") and not report["media"]["width"]:
                raise VidScoopError("no video stream found")
        except Exception as exc:
            errors += 1
            results.append({"file": name, "ok": False, "error": str(exc) or type(exc).__name__})
            continue
        if report["ok"]:
            passed += 1
        else:
            failed += 1
        results.append({"file": name, "ok": report["ok"], "issues_count": len(report["problems"])})
    return {"directory": str(root), "total": len(results), "passed": passed,
            "failed": failed, "errors": errors, "results": results}
