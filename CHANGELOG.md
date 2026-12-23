# Changelog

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
