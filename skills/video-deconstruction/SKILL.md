---
name: video-deconstruction
description: Tear down a reference video shot by shot: cuts, keyframes, lines, sound, pacing, and reverse-engineered image/video prompts. Use to learn from a viral or well-made video before producing your own version.
---

# Video Deconstruction

## Deterministic pass first (VidScoop CLI)
```bash
vidscoop analyze reference.mp4 -o teardown/ --srt reference.srt
```
This produces `report.html` (storyboard), `shots.json`/`shots.csv` (machine-readable shot list with aligned lines) and keyframes. Work from that evidence, not from memory of watching once.

## Analysis per shot
- Shot size, camera movement, subject action, transition
- Line/narration and its function (hook, info, emotion, payoff)
- Sound: music entry/exit, effects, silence used as punctuation
- Why this shot exists in the sequence; what breaks if it is removed

## Reverse prompts
For shots worth recreating, write two prompts: a still-image prompt (composition, subject, light, style) and a video prompt (action over time, camera, duration). Keep packaging (captions, stickers, UI) out of generation prompts — that is an editing layer.

## Output
Teardown report + a short "steal this, not that" list: structure and techniques to adopt, surface details to leave behind.

## Example
Input: `vidscoop analyze reference.mp4 -o teardown/ --srt reference.srt`
Evidence first: 14 shots, avg 2.1s/shot, 28.6 cuts/min, longest shot #9 (6.0s, the reveal).
Steal this: hook shot held 2x longer than average before the first cut. Not that: the burned-in caption font and sticker pack (packaging, not structure).
