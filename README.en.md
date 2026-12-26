# VidScoop — an AI short-video director's crew

[![CI](https://github.com/YangPengWei666/VidScoop/actions/workflows/ci.yml/badge.svg)](https://github.com/YangPengWei666/VidScoop/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Local-first video storyboard & QC CLI (not a downloader) plus agent skills.
中文说明: [README.md](README.md)

![Storyboard example](docs/example/storyboard.png)

Agent skills + a local shot-breakdown/QA CLI, distilled from real recurring
video series production (a Chinese folklore storytelling channel in English,
a Chinese emotional-copy series, and an AI short-drama learning account).

## CLI (local, no API key; needs ffmpeg/ffprobe)

```bash
pip install .   # after PyPI release: uvx vidscoop / pipx install vidscoop
vidscoop doctor
vidscoop analyze reference.mp4 -o teardown/ --srt reference.srt
vidscoop check episode.mp4 --srt episode.srt
```

- `analyze`: shot detection, per-shot keyframes (`--frames-per-shot 3` for
  start/mid/end), subtitle lines aligned to shots, rhythm metrics (avg shot
  length, cuts/min); exports a storyboard `report.html`, `report.md`, and
  machine-readable `shots.json` / `shots.csv`. Example: [docs/example](docs/example/README.md).
- `check`: pre-publish QA — loudness (LUFS/true peak), long silences, black
  and frozen spans, subtitle flash/overlap/reading-speed/overlong lines,
  aspect ratio. Exit code 1 = not ready, WARN does not block.

### SRT subtitles (`--srt`)

**Accepted input**

- UTF-8 with or without a leading BOM; LF, CRLF or CR line endings. Indices
  may be missing, duplicated or out of order. Blank separators are optional
  and may repeat.
- Example timing: `100:02:03,004 --> 100:02:04.500`. Use 1–9 ASCII digits
  for hours, two each for minutes and seconds (`00`–`59`), and exactly three
  for milliseconds after a comma or dot. Spaces around `-->` are optional.

**Parser and QA guarantees**

- `parse_srt(text: str)` is deterministic and does not raise on malformed
  text. Each valid timing line produces one cue in file order. No valid
  timing lines means `[]`.
- Start and end are finite, nonnegative seconds. Empty captions, overlaps,
  backwards starts and zero or negative durations survive parsing without
  sorting or retiming.
- Caption lines are trimmed and joined with one space. Internal spacing,
  numbers, literal arrows, HTML tags, CJK and emoji survive. Surrogate pairs
  are combined, unpaired surrogates become `U+FFFD`, and NUL is preserved
  and escaped in JSON.
- `check` numbers parsed cues from 1 in file order, ignoring source indices.
  It flags `bad_duration` for end ≤ start and `out_of_order` when a cue starts
  before the preceding cue's start. A cue gets one `overlap` if it shares
  positive time with any earlier file entry. Touching endpoints don't count.
- `analyze` assigns each cue by midpoint, retaining file order within a shot.
  A cut belongs to the next shot; the final endpoint is inclusive. Midpoints
  in gaps or outside the shots are not assigned.

**Known limitations**

- The CLI does not guess encodings. Non-UTF-8 files may fail before parsing.
  Only a complete timing line starts a cue; trailing positioning settings
  aren't supported. Malformed timing lines are literal text inside a caption
  and ignored outside one.
- A blank line ends a cue. Without a blank separator, a decimal-only line
  immediately before the next timing is treated as its index. Add a blank
  line after a numeric caption such as `42` to keep it as text.
- Original wrapping and styling aren't reproduced. Reading-speed and width
  checks use the joined text, including literal markup.
### `check`: platform presets

Use the optional `--platform` flag to set a target aspect ratio and minimum
resolution. You can combine it with the loudness `--preset`:

```bash
vidscoop check episode.mp4 --platform vertical --preset broadcast --srt episode.srt
```

| `--platform` | Aspect ratio | Minimum resolution (width × height, pixels) |
|---|---|---|
| `vertical` | 9:16 | 720x1280 |
| `horizontal` | 16:9 | 1280x720 |
| `square` | 1:1 | 1080x1080 |

An aspect ratio outside ±2% of the target fails the check (`FAIL`). Either
dimension below its minimum triggers only a warning (`WARN`). `vertical` also
tightens subtitle line-width limits. Checks use encoded dimensions and ignore
playback rotation metadata.
### Check a season of episodes

```bash
vidscoop check-batch episodes/
vidscoop check-batch episodes/ --recursive --pattern 'episode-*.mp4' --preset streaming --json
```

By default, `check-batch` checks `*.mp4` in the named directory using the `web`
loudness preset. Add `--recursive` to include subdirectories. It skips dot-prefixed
files and directories and checks each file once. If `episode-01.srt` sits next to
`episode-01.mp4`, VidScoop checks the subtitles automatically. The sidecar is optional.

The table shows up to 20 rows, prioritizing failed checks (`FAIL`) and file errors
(`ERROR`) when truncated. Corrupt files and matched non-videos count as `ERROR`
without stopping the batch. Totals cover the whole batch; `--json` includes every
file's result. Warnings don't count as issues or block a pass.

Exit codes: `0` if at least one file matched and all passed; `1` for any `FAIL`,
`ERROR`, or no matches; `2` for invalid arguments or an invalid directory.
### Single-image storyboard (optional)

```bash
vidscoop analyze demo.mp4 -o teardown/ --contact-sheet
```

This adds `teardown/contact-sheet.jpg` alongside the usual reports. The grid
shows the first extracted keyframe from each shot in order, labeled with the
shot number and start time (e.g. `#3 00:04.00`). Each 320×320 px cell preserves
the frame's aspect ratio with black padding. Six shots form a 3-column,
2-row grid (960×640 px).

The grid fits up to 6 columns and 16 rows. It includes the first 96 shots
with keyframes and warns if truncated. The reports still cover every shot.
If ffmpeg lacks `drawtext` or a usable font, VidScoop exports an unlabeled
grid with a warning. With `--json`, `contact_sheet` is the image path or
`null` if not requested or if export failed. See `warnings` for export errors.

## Skills

Seven SKILL.md skills in `skills/` for Claude Code / Codex and other
SKILL.md-compatible agents: director, scriptwriter, storyboard, art director,
video deconstruction, series pipeline, episode QA.

```bash
npx skills add YangPengWei666/VidScoop
```

Principles: sample first, batch second; diagnose before repairing; watch the
full cut yourself before delivery.

The original v0.1 feature (browser extension + local helper turning
Bilibili/YouTube videos into Markdown notes) is still in this repo; see the
Chinese README. MIT licensed.
