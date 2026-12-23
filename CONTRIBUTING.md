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
