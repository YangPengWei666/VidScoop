---
name: episode-qa
description: Pre-publish quality gate for a finished episode: subtitle timing and readability, loudness, silence gaps, BGM/voice balance, fixed-layer check against the previous episode. Use before every publish, no exceptions.
---

# Episode QA

## Deterministic checks (VidScoop CLI)
```bash
vidscoop check episode.mp4 --srt episode.srt
```
Covers loudness vs target, true peak, long silence gaps, subtitle flash/overlap/reading-speed, aspect ratio. Exit code 1 = not ready.

## Human/agent checks the CLI cannot do
- Watch the full cut once, start to finish, at normal speed. No scrubbing.
- Subtitles: aligned to speech, not covering faces, consistent style with the series.
- BGM: runs the full picture length, no audible seams, does not fight the voice; fades are intentional, not truncation.
- Fixed layers present: title cards, corner marks, end card — compare side by side with the previous episode.
- Narration pauses sound like a person breathing, not a metronome.

## Verdict
Pass / fail with a defect list ordered by severity. Defects go back to the stage that caused them; do not patch the export.
