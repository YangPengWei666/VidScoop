"""Storyboard reports and contact-sheet export."""
from __future__ import annotations

import csv
import html
import json
import math
import tempfile
from dataclasses import asdict
from pathlib import Path

from ._ffmpeg import VidScoopError, _run
from .shots import Shot, rhythm_stats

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
