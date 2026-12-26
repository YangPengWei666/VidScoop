"""End-to-end shot breakdown workflow."""
from __future__ import annotations

import subprocess
from pathlib import Path

from ._ffmpeg import VidScoopError
from .probe import probe
from .report import CONTACT_SHEET_MAX_SHOTS, _write_contact_sheet, write_reports
from .shots import detect_shots, extract_keyframes, rhythm_stats
from .subtitles import _read_srt, assign_cues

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
