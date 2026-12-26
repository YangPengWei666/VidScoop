"""VidScoop CLI: shot breakdown and pre-publish QA for videos and folders."""
from __future__ import annotations

import argparse
import json
import sys
from itertools import chain, islice

from . import __version__
from .core import (CONTACT_SHEET_MAX_SHOTS, PLATFORM_PRESETS, PRESETS,
                   VidScoopError, analyze, check, check_batch, doctor)


_BATCH_ROW_LIMIT = 20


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
    p_an.add_argument("--contact-sheet", action="store_true",
                      help=f"export contact-sheet.jpg using the first keyframe per shot "
                           f"(320x320 cells; truncate after {CONTACT_SHEET_MAX_SHOTS} shots with a warning)")
    p_an.add_argument("--json", action="store_true",
                      help="print machine-readable JSON to stdout (only JSON)")
    p_an.add_argument("-q", "--quiet", action="store_true", help="print nothing on success")

    sub.add_parser("doctor", help="check ffmpeg/ffprobe availability and versions")
    p_ck = sub.add_parser("check", help="pre-publish QA: loudness, silence, subtitles, aspect")
    p_ck.add_argument("video")
    p_ck.add_argument("--srt", help="optional .srt to validate")
    p_ck.add_argument("--target-lufs", type=float, default=None,
                      help="override preset loudness target")
    p_ck.add_argument("--lang", choices=("en", "zh"), default="en",
                      help="subtitle profile: en 20cps/42chars, zh 9cps (Netflix guides)")

    p_batch = sub.add_parser(
        "check-batch", help="run pre-publish QA on a folder of videos",
        description="Skip dot-prefixed files and directories. Check each file once, using "
                    "the first matching path and its same-stem .srt if present. Matched "
                    "non-videos count as errors. Issue counts exclude warnings. "
                    f"Above {_BATCH_ROW_LIMIT} files the table shows failures and errors first "
                    f"and stops at {_BATCH_ROW_LIMIT} rows. Use --json for all results.",
        epilog="For compatibility with check, exit 0 only if all files pass. Failed checks "
               "and file errors both exit 1; see separate totals to distinguish them. "
               "If no files match, exit 1 with zero totals.")
    p_batch.add_argument("directory", metavar="DIR")
    p_batch.add_argument("--pattern", default="*.mp4", help="file glob (default: *.mp4)")
    p_batch.add_argument("--recursive", action="store_true", help="include subdirectories")
    for command in (p_ck, p_batch):
        command.add_argument("--preset", choices=tuple(PRESETS), default="web",
                             help="loudness preset (default: web -14 LUFS convention)")
        command.add_argument("--platform", choices=tuple(PLATFORM_PRESETS),
                             help="check aspect and minimum resolution; vertical also tightens subtitle limits")
        command.add_argument("--json", action="store_true", help="print machine-readable JSON")

    args = parser.parse_args(argv)
    try:
        return _dispatch(args)
    except VidScoopError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _batch_table_rows(rows: list[dict], limit: int = _BATCH_ROW_LIMIT) -> list[dict]:
    """Preserve path order unless capped, then prioritize non-passes in path order."""
    if len(rows) <= limit:
        return rows
    problems = (row for row in rows if not row["ok"])
    passes = (row for row in rows if row["ok"])
    return list(islice(chain(problems, passes), limit))


def _print_batch(result: dict) -> None:
    rows = _batch_table_rows(result["results"])
    width = max([len("File")] + [len(row["file"]) for row in rows])
    print(f"{'File':<{width}}  Status  Issues")
    for row in rows:
        if "error" in row:
            message = " ".join(row["error"].splitlines())
            print(f"{row['file']:<{width}}  ERROR   -  {message}")
        else:
            status = "PASS" if row["ok"] else "FAIL"
            print(f"{row['file']:<{width}}  {status:<6}  {row['issues_count']}")
    if not rows:
        print("No files matched.")
    elif len(rows) < result["total"]:
        print(f"Showing {len(rows)} of {result['total']} files. Use --json for all results.")
    print(f"Total: {result['total']}  Passed: {result['passed']}  "
          f"Failed: {result['failed']}  Errors: {result['errors']}")


def _dispatch(args) -> int:
    if args.command == "doctor":
        info = doctor()
        for tool, version in info.items():
            print(f"{tool}: {version or 'NOT FOUND'}")
        return 0 if all(info.values()) else 1
    if args.command == "analyze":
        result = analyze(args.video, args.out, srt=args.srt,
                         threshold=args.threshold,
                         frames_per_shot=args.frames_per_shot,
                         contact_sheet=args.contact_sheet)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif not args.quiet:
            r = result["rhythm"]
            print(f"{result['shots']} shots, avg {r.get('avg_shot_s')}s/shot, "
                  f"{r.get('cuts_per_minute')} cuts/min -> {result['out_dir']}/report.html")
            if result["contact_sheet"]:
                print(f"contact sheet: {result['contact_sheet']}")
            for warning in result.get("warnings", []):
                print(f"  WARN {warning}", file=sys.stderr)
        return 0

    if args.command == "check-batch":
        result = check_batch(args.directory, pattern=args.pattern, recursive=args.recursive,
                             preset=args.preset, platform=args.platform)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            _print_batch(result)
        return 0 if result["total"] and result["passed"] == result["total"] else 1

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
