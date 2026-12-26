"""VidScoop CLI: analyze (shot breakdown) and check (pre-publish QA)."""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .core import PLATFORM_PRESETS, VidScoopError, analyze, check, doctor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="vidscoop",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        description="Local video shot breakdown and pre-publish QA. No API key needed.",
        epilog="Exit codes: 0 ok / check passed · 1 check failed or doctor "
               "missing tools · 2 usage or environment error.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_an = sub.add_parser("analyze", help="detect shots, extract keyframes, write storyboard reports")
    p_an.add_argument("video")
    p_an.add_argument("-o", "--out", default="vidscoop-out")
    p_an.add_argument("--srt", help="optional .srt to align lines to shots")
    p_an.add_argument("--threshold", type=float, default=0.4,
                      help="scene-change threshold 0-1 (lower = more shots)")
    p_an.add_argument("--frames-per-shot", type=int, default=1, choices=(1, 2, 3),
                      help="keyframes per shot: 1=midpoint, 3=start/mid/end")
    p_an.add_argument("--json", action="store_true",
                      help="print machine-readable JSON to stdout (only JSON)")
    p_an.add_argument("-q", "--quiet", action="store_true", help="print nothing on success")

    sub.add_parser("doctor", help="check ffmpeg/ffprobe availability and versions")
    p_ck = sub.add_parser("check", help="pre-publish QA: loudness, silence, subtitles, aspect")
    p_ck.add_argument("video")
    p_ck.add_argument("--srt", help="optional .srt to validate")
    p_ck.add_argument("--target-lufs", type=float, default=None,
                      help="override preset loudness target")
    p_ck.add_argument("--preset", choices=("web", "streaming", "broadcast"),
                      default="web", help="loudness preset (default: web -14 LUFS convention)")
    p_ck.add_argument("--platform", choices=tuple(PLATFORM_PRESETS),
                      help="check aspect and minimum resolution; vertical also tightens subtitle limits")
    p_ck.add_argument("--lang", choices=("en", "zh"), default="en",
                      help="subtitle profile: en 20cps/42chars, zh 9cps (Netflix guides)")
    p_ck.add_argument("--json", action="store_true", help="print machine-readable JSON")

    args = parser.parse_args(argv)
    try:
        return _dispatch(args)
    except VidScoopError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _dispatch(args) -> int:
    if args.command == "doctor":
        info = doctor()
        for tool, version in info.items():
            print(f"{tool}: {version or 'NOT FOUND'}")
        return 0 if all(info.values()) else 1
    if args.command == "analyze":
        result = analyze(args.video, args.out, srt=args.srt,
                         threshold=args.threshold,
                         frames_per_shot=args.frames_per_shot)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif not args.quiet:
            r = result["rhythm"]
            print(f"{result['shots']} shots, avg {r.get('avg_shot_s')}s/shot, "
                  f"{r.get('cuts_per_minute')} cuts/min -> {result['out_dir']}/report.html")
        return 0

    result = check(args.video, srt=args.srt, target_lufs=args.target_lufs,
                   preset=args.preset, lang=args.lang, platform=args.platform)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        loud = result["loudness"]
        if loud:
            print(f"loudness: {loud['integrated_lufs']} LUFS, "
                  f"true peak {loud['true_peak_dbtp']} dBTP")
        print(f"silence gaps: {len(result['silence_gaps'])}, "
              f"subtitle issues: {len(result['subtitle_issues'])}, "
              f"black spans: {len(result['black_spans'])}, "
              f"freeze spans: {len(result['freeze_spans'])}")
        for warning in result["warnings"]:
            print(f"  WARN {warning}")
        for problem in result["problems"]:
            print(f"  FAIL {problem}")
        print("OK" if result["ok"] else "NOT READY")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
