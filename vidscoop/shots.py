"""Shot detection, keyframe extraction and rhythm metrics."""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path

from ._ffmpeg import _run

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
