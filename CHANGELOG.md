# Changelog

## Unreleased
- SRT: recover cues across missing separators and mixed line endings, preserve
  numeric captions and literal arrows, and reject malformed or oversized
  timestamps without crashing. Normalize unpaired surrogates for UTF-8 reports.
  `check` now distinguishes `out_of_order` from `overlap` and detects nested
  overlaps. `analyze` uses binary search for midpoint alignment and skips gaps.
  Added seeded parser tests and a reproducible benchmark in `tests/bench_srt.py`.
- `check --platform {vertical,horizontal,square}`: fail on aspect ratios outside
  ±2% of the target and warn on low resolution. Vertical video gets stricter
  subtitle line-width checks. Works alongside the loudness `--preset`.
- `analyze --contact-sheet`: export `contact-sheet.jpg` with shot numbers and
  start times for the first 96 shots with keyframes. Missing `drawtext` or
  fonts yield an unlabeled grid. Export failures warn without blocking reports.
- Refactor: split `vidscoop/core.py` into focused modules without changing CLI
  behavior, analysis results, or report formats. The `vidscoop.core` shim
  guarantees compatibility for all existing imports. See the [contributor notes](CONTRIBUTING.md#python-compatibility-after-the-core-split)
  for updated patch targets and pickle paths.
- `analyze`: rhythm metrics (avg/median shot length, cuts/min, longest shot),
  `--frames-per-shot 1|2|3`, friendlier errors (missing ffmpeg/file/subtitles,
  bad threshold), Chinese paths verified.
- `check`: black-span and frozen-span detection, overlong subtitle line
  (safe-area rough check, CJK-aware width), no-audio warning, WARN vs FAIL.
- Fixed missed black spans when ffmpeg prints timestamps without a space
  after the colon (for example, `black_start:2`).
- `check-batch`: run QA on a folder of episodes with optional recursion, glob
  filtering, automatic `.srt` sidecars, and per-file error handling. Shows up to
  20 rows or all results with `--json`. Exits 1 on failures, errors, or no matches.
- `vidscoop doctor` environment self-check.
- Skills: worked example added to all 7 skills.
- Docs: storyboard example under `docs/example/`, ROADMAP, PyPI checklist.

## v0.2.0 — 2026-12-24

VidScoop grows from a browser capture tool into a local-first shot
breakdown and episode QA toolkit for AI short-video production.

### Added
- `vidscoop analyze` — automatic shot detection, one keyframe per shot,
  subtitle lines aligned to shots, exports `report.html` storyboard,
  `report.md`, `shots.json` and `shots.csv`. Pure local, no API key,
  only requires ffmpeg.
- `vidscoop check` — pre-publish QA: aspect ratio, integrated loudness
  (LUFS) and true peak, long silences, subtitle flash/overlap/reading
  speed. Non-zero exit code on failure, CI friendly.
- AI video director skill pack under `skills/`: director, scriptwriter,
  storyboard, art director, video deconstruction, series pipeline and
  episode QA — agent skills distilled from a production pipeline that
  ships real series episodes.
- English README, CONTRIBUTING guide, issue templates, packaging via
  `pyproject.toml`, unit tests including an end-to-end synthetic video.

### Known limitations
- Scene detection is luminance based; equal-luminance hard cuts can be
  missed. Tune with `--threshold`.
- ASR transcription inside `analyze` is not wired yet; pass `--srt`.
