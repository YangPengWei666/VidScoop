# Troubleshooting (by symptom)
| Symptom | Cause | Fix |
|---|---|---|
| `missing ffmpeg on PATH` | ffmpeg not installed | `vidscoop doctor` shows install command per OS |
| analyze finds 1 shot in a cut-heavy video | threshold too high / equal-luminance cuts | `--threshold 0.25`, check `cut_score` in shots.json |
| check FAIL loudness but it sounds fine | wrong preset for the platform | web=-14 convention, streaming=-18, broadcast=-23 (EBU R128) |
| subtitle `too_fast` on Chinese lines | reading EN profile | `--lang zh` (9 CPS profile) |
| frozen span WARN on a still-image episode | intentional stills | accept the WARN, note it in qa-report |
| keyframes missing for some shots | very short shots merged | lower `--threshold` or accept merged shot |
