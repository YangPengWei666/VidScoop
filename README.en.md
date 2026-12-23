# VidScoop — an AI short-video director's crew

Agent skills + a local shot-breakdown/QA CLI, distilled from real recurring
video series production (a Chinese folklore storytelling channel in English,
a Chinese emotional-copy series, and an AI short-drama learning account).

## CLI (local, no API key; needs ffmpeg/ffprobe)

```bash
pip install .
vidscoop analyze reference.mp4 -o teardown/ --srt reference.srt
vidscoop check episode.mp4 --srt episode.srt
```

- `analyze`: shot detection, per-shot keyframes, subtitle lines aligned to
  shots; exports a storyboard `report.html`, `report.md`, and machine-readable
  `shots.json` / `shots.csv` for agents and scripts.
- `check`: pre-publish QA — loudness (LUFS/true peak), long silences,
  subtitle flash/overlap/reading-speed, aspect ratio. Exit code 1 = not ready.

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
