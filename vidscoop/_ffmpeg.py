"""Shared ffmpeg runner and user-facing error type."""
from __future__ import annotations

import subprocess

def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


class VidScoopError(RuntimeError):
    """User-facing error with an actionable message."""
