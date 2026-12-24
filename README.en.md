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
