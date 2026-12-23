"""VidScoop CLI: analyze (shot breakdown) and check (pre-publish QA)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .core import analyze, check


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="vidscoop",
        description="Local video shot breakdown and pre-publish QA. No API key needed.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_an = sub.add_parser("analyze", help="detect shots, extract keyframes, write storyboard reports")
    p_an.add_argument("video")
    p_an.add_argument("-o", "--out", default="vidscoop-out")
    p_an.add_argument("--srt", help="optional .srt to align lines to shots")
    p_an.add_argument("--threshold", type=float, default=0.4,
                      help="scene-change threshold 0-1 (lower = more shots)")

    p_ck = sub.add_parser("check", help="pre-publish QA: loudness, silence, subtitles, aspect")
    p_ck.add_argument("video")
    p_ck.add_argument("--srt", help="optional .srt to validate")
    p_ck.add_argument("--target-lufs", type=float, default=-14.0)
    p_ck.add_argument("--json", action="store_true", help="print machine-readable JSON")

    args = parser.parse_args(argv)
    if not Path(args.video).exists():
        print(f"error: file not found: {args.video}", file=sys.stderr)
        return 2

    if args.command == "analyze":
        result = analyze(args.video, args.out, srt=args.srt, threshold=args.threshold)
        print(f"{result['shots']} shots -> {result['out_dir']}/report.html")
        return 0

    result = check(args.video, srt=args.srt, target_lufs=args.target_lufs)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        loud = result["loudness"]
        if loud:
            print(f"loudness: {loud['integrated_lufs']} LUFS, "
                  f"true peak {loud['true_peak_dbtp']} dBTP")
        print(f"silence gaps: {len(result['silence_gaps'])}, "
              f"subtitle issues: {len(result['subtitle_issues'])}")
        for problem in result["problems"]:
            print(f"  FAIL {problem}")
        print("OK" if result["ok"] else "NOT READY")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
