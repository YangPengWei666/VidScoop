"""Pre-publish QA: loudness, silence, black/freeze spans, platform presets."""
from __future__ import annotations

import json
import re
import stat
from math import gcd
from pathlib import Path

from ._ffmpeg import VidScoopError, _run
from .probe import probe
from .subtitles import SUBTITLE_PROFILES, _read_srt, subtitle_issues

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
