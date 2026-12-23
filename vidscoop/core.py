"""Deterministic local video analysis built on ffmpeg/ffprobe.

No API key, no network: shot detection, keyframes, subtitle alignment,
loudness and silence measurement all run on the user's machine.
"""
from __future__ import annotations

import csv
import html
import json
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def probe(path: str | Path) -> dict:
    """Return normalized media info from ffprobe."""
    out = _run([
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ])
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {out.stderr.strip()}")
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
    lines: list[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return round(self.end - self.start, 3)


def parse_scene_times(stderr: str) -> list[float]:
    """Extract pts_time values from ffmpeg showinfo output."""
    times = []
    for m in re.finditer(r"pts_time:([0-9]+(?:\.[0-9]+)?)", stderr):
        t = float(m.group(1))
        if t > 0.05:
            times.append(t)
    return sorted(set(times))


def detect_shots(path: str | Path, duration: float, threshold: float = 0.4,
                 min_shot: float = 0.8) -> list[Shot]:
    """Detect hard cuts with ffmpeg scene selection; merge too-short shots."""
    base = ["ffmpeg", "-i", str(path),
            "-vf", f"select='gt(scene,{threshold})',showinfo"]
    # ffmpeg >= 7 renamed -vsync to -fps_mode; support both.
    out = _run(base + ["-fps_mode", "vfr", "-f", "null", "-"])
    if out.returncode != 0 and "fps_mode" in out.stderr:
        out = _run(base + ["-vsync", "vfr", "-f", "null", "-"])
    cuts = [t for t in parse_scene_times(out.stderr) if t < duration - 0.05]
    bounds = [0.0]
    for t in cuts:
        if t - bounds[-1] >= min_shot:
            bounds.append(t)
    bounds.append(duration)
    return [Shot(i + 1, round(bounds[i], 3), round(bounds[i + 1], 3))
            for i in range(len(bounds) - 1)]


def extract_keyframes(path: str | Path, shots: list[Shot], out_dir: Path) -> None:
    frames = out_dir / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    for shot in shots:
        mid = shot.start + (shot.end - shot.start) / 2
        name = f"shot-{shot.index:03d}.jpg"
        _run([
            "ffmpeg", "-y", "-ss", f"{mid:.3f}", "-i", str(path),
            "-frames:v", "1", "-q:v", "3", str(frames / name),
        ])
        if (frames / name).exists():
            shot.keyframe = f"frames/{name}"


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


def _srt_time(s: str) -> float:
    h, m, rest = s.strip().split(":")
    sec, ms = rest.replace(".", ",").split(",")
    return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000


def parse_srt(text: str) -> list[Cue]:
    cues = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        timing = next((ln for ln in lines if "-->" in ln), None)
        if not timing:
            continue
        start_s, end_s = timing.split("-->")
        body = " ".join(ln for ln in lines if "-->" not in ln and not ln.strip().isdigit())
        cues.append(Cue(_srt_time(start_s), _srt_time(end_s), body.strip()))
    return cues


def assign_cues(shots: list[Shot], cues: list[Cue]) -> None:
    for cue in cues:
        mid = (cue.start + cue.end) / 2
        for shot in shots:
            if shot.start <= mid < shot.end or (shot is shots[-1] and mid <= shot.end):
                shot.lines.append(cue.text)
                break


def subtitle_issues(cues: list[Cue], max_cps: float = 20.0) -> list[dict]:
    issues = []
    prev = None
    for i, cue in enumerate(cues, 1):
        if cue.end <= cue.start:
            issues.append({"cue": i, "kind": "bad_duration", "detail": f"{cue.start:.2f}-{cue.end:.2f}"})
        if cue.cps > max_cps:
            issues.append({"cue": i, "kind": "too_fast", "detail": f"{cue.cps} cps > {max_cps}"})
        if cue.end - cue.start < 0.5:
            issues.append({"cue": i, "kind": "flash", "detail": f"{cue.end - cue.start:.2f}s"})
        if prev and cue.start < prev.end:
            issues.append({"cue": i, "kind": "overlap", "detail": f"starts {prev.end - cue.start:.2f}s before previous ends"})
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


# ---------- reports ----------

def fmt_time(t: float) -> str:
    m, s = divmod(t, 60)
    return f"{int(m):02d}:{s:05.2f}"


def write_reports(info: dict, shots: list[Shot], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {"media": info, "shots": [asdict(s) | {"duration": s.duration} for s in shots]}
    (out_dir / "shots.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(out_dir / "shots.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["shot", "start", "end", "duration", "keyframe", "lines"])
        for s in shots:
            w.writerow([s.index, s.start, s.end, s.duration, s.keyframe, " / ".join(s.lines)])
    md = [f"# Shot breakdown: {Path(info['path']).name}", "",
          f"- Duration: {info['duration']:.2f}s · {info.get('width')}x{info.get('height')} · {info.get('fps')} fps",
          f"- Shots: {len(shots)}", "",
          "| # | Time | Dur | Lines |", "|---|---|---|---|"]
    for s in shots:
        md.append(f"| {s.index} | {fmt_time(s.start)}-{fmt_time(s.end)} | {s.duration}s | {' / '.join(s.lines)} |")
    (out_dir / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    cards = []
    for s in shots:
        img = f'<img src="{html.escape(s.keyframe)}" alt="shot {s.index}">' if s.keyframe else ""
        lines = html.escape(" / ".join(s.lines))
        cards.append(
            f'<figure>{img}<figcaption>#{s.index} {fmt_time(s.start)}-{fmt_time(s.end)}'
            f' ({s.duration}s)<br>{lines}</figcaption></figure>')
    page = ("<!doctype html><meta charset='utf-8'>"
            f"<title>Shot breakdown</title>"
            "<style>body{font-family:system-ui;margin:24px;background:#111;color:#eee}"
            ".grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:16px}"
            "figure{margin:0}img{width:100%;border-radius:8px}figcaption{font-size:13px;opacity:.85;margin-top:6px}</style>"
            f"<h1>{html.escape(Path(info['path']).name)}</h1>"
            f"<p>{info['duration']:.2f}s · {len(shots)} shots</p>"
            f"<div class='grid'>{''.join(cards)}</div>")
    (out_dir / "report.html").write_text(page, encoding="utf-8")


def analyze(path: str | Path, out_dir: str | Path, srt: str | Path | None = None,
            threshold: float = 0.4) -> dict:
    info = probe(path)
    shots = detect_shots(path, info["duration"], threshold=threshold)
    out = Path(out_dir)
    extract_keyframes(path, shots, out)
    if srt:
        cues = parse_srt(Path(srt).read_text(encoding="utf-8-sig"))
        assign_cues(shots, cues)
    write_reports(info, shots, out)
    return {"media": info, "shots": len(shots), "out_dir": str(out)}


def check(path: str | Path, srt: str | Path | None = None,
          target_lufs: float = -14.0) -> dict:
    info = probe(path)
    problems: list[str] = []
    if info["width"] and info["height"]:
        ratio = info["width"] / info["height"]
        if abs(ratio - 9 / 16) > 0.02 and abs(ratio - 16 / 9) > 0.02 and abs(ratio - 1) > 0.02:
            problems.append(f"unusual aspect ratio {info['width']}x{info['height']}")
    loud = measure_loudness(path) if info["has_audio"] else {}
    if loud:
        if abs(loud["integrated_lufs"] - target_lufs) > 2:
            problems.append(f"loudness {loud['integrated_lufs']} LUFS, target {target_lufs}±2")
        if loud["true_peak_dbtp"] > -1.0:
            problems.append(f"true peak {loud['true_peak_dbtp']} dBTP above -1")
    gaps = detect_silence(path) if info["has_audio"] else []
    long_gaps = [g for g in gaps if g["duration"] > 1.5 and g["start"] > 0.5]
    if long_gaps:
        problems.append(f"{len(long_gaps)} silence gap(s) over 1.5s")
    issues = []
    if srt:
        cues = parse_srt(Path(srt).read_text(encoding="utf-8-sig"))
        issues = subtitle_issues(cues)
        if issues:
            problems.append(f"{len(issues)} subtitle issue(s)")
    return {"media": info, "loudness": loud, "silence_gaps": gaps,
            "subtitle_issues": issues, "problems": problems,
            "ok": not problems}
