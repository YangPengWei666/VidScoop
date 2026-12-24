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

## Example
```
$ vidscoop check episode.mp4 --srt episode.srt
loudness: -21.3 LUFS, true peak -7.1 dBTP
silence gaps: 3, subtitle issues: 2, black spans: 0, freeze spans: 1
  WARN 1 frozen span(s) over 3s (stalled generation or intentional still?)
  FAIL loudness -21.3 LUFS, target -14±2
NOT READY
```
Verdict: fail, back to mix stage for loudness; freeze at 0:31 checked by eye — intentional still, keep.
