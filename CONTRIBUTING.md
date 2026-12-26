# Contributing

Issues and PRs welcome. This project is maintained from real production use;
changes that come with a real video case (what broke, what the fix does) land
fastest.

- CLI: Python 3.10+, standard library only; ffmpeg/ffprobe are external tools.
- Run tests before sending a PR: `python -m unittest discover -s tests`
- Skills in `skills/` are plain Markdown with YAML frontmatter
  (`name`, `description`). Keep them model-agnostic and free of personal data.
- No telemetry, no bundled API keys, no platform-bypass features. Local files
  are the front door; link handling stays with the user's own tools.

## Module dependencies

Each arrow means “imports” within `vidscoop`. The implementation modules never
import `core`; only the CLI uses the compatibility shim.

```text
__main__   -> cli
cli        -> core, __init__ (version)
core       -> analyze, qc, probe, report, shots, subtitles, _ffmpeg
analyze    -> probe, report, shots, subtitles, _ffmpeg
qc         -> probe, subtitles, _ffmpeg
report     -> shots
subtitles  -> shots, _ffmpeg
probe      -> _ffmpeg
shots      -> _ffmpeg
```

## Python compatibility after the core split

`vidscoop.core` re-exports the original objects. **Rebinding a name on `core`
no longer replaces it inside a moved function.** Patch the module that looks
up the name, not necessarily the one that defines it. For example, replace
`patch("vidscoop.core.probe")` with `patch("vidscoop.analyze.probe")` for
`analyze()` or `patch("vidscoop.qc.probe")` for `check()`. This keeps the
implementation modules independent of the compatibility shim.

| Patch under | Names looked up at runtime |
| --- | --- |
| `vidscoop.analyze` | `probe`, `detect_shots`, `extract_keyframes`, `_read_srt`, `assign_cues`, `write_reports`, `rhythm_stats`, `VidScoopError`, `Path` |
| `vidscoop.qc` | `probe`, `PRESETS`, `SUBTITLE_PROFILES`, `measure_loudness`, `detect_silence`, `_read_srt`, `subtitle_issues`, `detect_black`, `detect_freeze`, `_parse_spans`, `_run`, `VidScoopError`, `json`, `re` |
| `vidscoop.probe` | `require_ffmpeg`, `_run`, `VidScoopError`, `shutil`, `Path`, `json` |
| `vidscoop.shots` | `_run`, `parse_scene_scores`, `Shot`, `re`, `statistics` |
| `vidscoop.subtitles` | `parse_srt`, `_srt_time`, `Cue`, `VidScoopError`, `Path`, `re` |
| `vidscoop.report` | `rhythm_stats`, `fmt_time`, `asdict`, `Path`, `csv`, `html`, `json` |
| `vidscoop._ffmpeg` | `subprocess` |
| `vidscoop.cli` (unchanged) | `analyze`, `check`, `doctor`, `VidScoopError`, `json` |

For one mock across all tool invocations, patch `vidscoop._ffmpeg.subprocess.run`.
This changes the shared stdlib module, unlike rebinding `core.subprocess`.
Likewise, `patch.dict(core.PRESETS, ...)` still changes the shared dictionary.

`core.Shot` and `core.Cue` are the same classes as `vidscoop.shots.Shot` and
`vidscoop.subtitles.Cue`. Type checks and field-based reports are unchanged.
Old pickles resolve through `vidscoop.core`; new pickles and code inspecting
`__class__.__module__` see the new module paths. Loading a new pickle requires
those modules, so it will not work in a pre-split installation.
