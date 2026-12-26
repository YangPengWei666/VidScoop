# Roadmap

## v0.2.x (now)
- [x] `analyze`: shot detection, keyframes, subtitle alignment, rhythm metrics
- [x] `check`: loudness, silence, black/freeze spans, subtitle QA, exit codes
- [x] 7 director-crew agent skills with worked examples
- [ ] CI workflow live on GitHub
- [ ] v0.2.0 GitHub release + storyboard example in README

## v0.3 (next)
- [ ] PyPI release (`uvx vidscoop` / `pipx install vidscoop`) via Trusted Publishing
- [ ] Optional ASR: `--asr` with faster-whisper as an optional extra, still local
- [ ] OCR of burned-in captions as an optional extra
- [x] Platform presets for `check` (vertical short / horizontal / square targets)
- [ ] Skills distribution: skills.sh listing, agentskill.sh submission
- [ ] `analyze --contact-sheet` single-image storyboard export

## Later / ideas
- Scene-detection benchmark on a small public test set with published numbers
- Batch mode for a folder of episodes (series QA in one command)
- HTML report: click a shot to seek in the source video

Non-goals: downloading videos, bypassing platform restrictions, cloud
processing, fake engagement. Local files in, reports out.
