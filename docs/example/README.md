# Example output (synthetic demo)

Generated with VidScoop itself from a synthetic 12s vertical video
(six solid-color shots + tone) and `demo.srt`:

```bash
vidscoop analyze demo.mp4 -o docs/example --srt demo.srt
# 6 shots, avg 2.0s/shot, 30.0 cuts/min -> docs/example/report.html
vidscoop check demo.mp4 --srt demo.srt
# loudness: -22.75 LUFS ... FAIL loudness, NOT READY (exit 1)
```

Files: `report.html` storyboard, `report.md`, `shots.json`, `shots.csv`,
`frames/` keyframes, `storyboard.png` contact sheet. The check failure is
real: the synthetic tone is too quiet, which is exactly what `check` is for.
