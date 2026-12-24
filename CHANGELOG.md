# Changelog

## Unreleased
- `analyze`: rhythm metrics (avg/median shot length, cuts/min, longest shot),
  `--frames-per-shot 1|2|3`, friendlier errors (missing ffmpeg/file/subtitles,
  bad threshold), Chinese paths verified.
- `check`: black-span and frozen-span detection, overlong subtitle line
  (safe-area rough check, CJK-aware width), no-audio warning, WARN vs FAIL.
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
