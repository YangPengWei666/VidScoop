"""SRT parsing, cue-to-shot alignment and subtitle QA."""
from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass
from heapq import heappop, heappush
from pathlib import Path

from ._ffmpeg import VidScoopError
from .shots import Shot

@dataclass
class Cue:
    start: float
    end: float
    text: str

    @property
    def cps(self) -> float:
        dur = max(self.end - self.start, 0.001)
        return round(len(self.text.replace(" ", "")) / dur, 1)


_SRT_TIME = re.compile(r"(\d{1,9}):([0-5]\d):([0-5]\d)[,.](\d{3})", re.ASCII)


def _srt_time(s: str) -> float | None:
    """Parse H:MM:SS,mmm (or .mmm), returning None for invalid fields.

    One to nine hour digits allow long recordings while keeping integer
    conversions bounded and adjacent milliseconds distinct in float seconds.
    """
    match = _SRT_TIME.fullmatch(s.strip())
    if not match:
        return None
    hours, minutes, seconds, millis = map(int, match.groups())
    return ((hours * 3600 + minutes * 60 + seconds) * 1000 + millis) / 1000


def _srt_timing(line: str) -> tuple[float, float] | None:
    left, arrow, right = line.partition("-->")
    if not arrow:
        return None
    start, end = _srt_time(left), _srt_time(right)
    if start is None or end is None:
        return None
    return start, end


def parse_srt(text: str) -> list[Cue]:
    """Read any string in file order, ignoring junk outside cues without raising.

    Each valid timing starts a cue, even without a blank separator. Keep empty
    cues, overlaps and nonpositive durations for subtitle_issues. A blank line
    ends the body; otherwise only a decimal index immediately before the next
    timing is discarded. Join trimmed lines literally, including tags and arrows.
    Combine surrogate pairs and replace unpaired surrogates with U+FFFD so
    captions can be written to UTF-8 reports. NUL is preserved (escaped in JSON).
    """
    if not text.isascii() and re.search(r"[\ud800-\udfff]", text):
        text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    cues = []
    timing = None
    body = []
    lines = text.removeprefix("\ufeff").splitlines()
    lines.append("")
    for raw in lines:
        line = raw.strip()
        next_timing = _srt_timing(line)
        if line and next_timing is None:
            if timing is not None:
                body.append(line)
            continue
        if timing is not None:
            if next_timing is not None and body and body[-1].isdecimal():
                body.pop()
            cues.append(Cue(*timing, " ".join(body)))
            body.clear()
        timing = next_timing
    return cues


def assign_cues(shots: list[Shot], cues: list[Cue]) -> None:
    """Assign by midpoint to non-overlapping shots, preserving cue file order."""
    shots = sorted(shots, key=lambda shot: shot.start)
    starts = [shot.start for shot in shots]
    for cue in cues:
        mid = (cue.start + cue.end) / 2
        position = bisect_right(starts, mid) - 1
        if position < 0:
            continue
        shot = shots[position]
        if mid < shot.end or (shot is shots[-1] and mid == shot.end):
            shot.lines.append(cue.text)


SUBTITLE_PROFILES = {
    # Netflix timed-text guides: EN 42 chars/line, 20 CPS adult;
    # ZH figures are consistent secondary citations, verify before
    # treating as contract. Common: 0.83-7s per cue, max 2 lines.
    "en": {"max_cps": 20.0, "max_line_chars": 42, "vertical_max_line_chars": 32,
           "source": "Netflix EN guide"},
    "zh": {"max_cps": 9.0, "max_line_chars": 32, "vertical_max_line_chars": 24,
           "source": "Netflix ZH guide (secondary)"},
}


def _cue_overlaps(cues: list[Cue]) -> dict[int, tuple[int, float]]:
    """Find one earlier file entry overlapping each cue, in O(n log n) time.

    Sweep by start time, keeping the lowest active file index atop the heap.
    Every other active cue has already overlapped a lower index, so only the
    top and the new cue need comparing. Expire entries as they reach the top.
    """
    active = []
    overlaps = {}
    for position, cue in sorted(enumerate(cues, 1), key=lambda item: item[1].start):
        if cue.end <= cue.start:
            continue
        while active and active[0][1] <= cue.start:
            heappop(active)
        if active:
            other, end = active[0]
            earlier, later = sorted((position, other))
            overlaps.setdefault(later, (earlier, min(end, cue.end) - cue.start))
        heappush(active, (position, cue.end))
    return overlaps


def subtitle_issues(cues: list[Cue], max_cps: float = 20.0,
                    max_line_chars: int = 44) -> list[dict]:
    issues = []
    overlaps = _cue_overlaps(cues)
    prev = None
    for i, cue in enumerate(cues, 1):
        if cue.end <= cue.start:
            issues.append({"cue": i, "kind": "bad_duration", "detail": f"{cue.start:.2f}-{cue.end:.2f}"})
        if cue.cps > max_cps:
            issues.append({"cue": i, "kind": "too_fast", "detail": f"{cue.cps} cps > {max_cps}"})
        if cue.end - cue.start < 0.5:
            issues.append({"cue": i, "kind": "flash", "detail": f"{cue.end - cue.start:.2f}s"})
        elif cue.end - cue.start < 0.83:
            issues.append({"cue": i, "kind": "short_cue",
                           "detail": f"{cue.end - cue.start:.2f}s < 0.83s (Netflix min)"})
        if cue.end - cue.start > 7.0:
            issues.append({"cue": i, "kind": "long_cue",
                           "detail": f"{cue.end - cue.start:.2f}s > 7s (Netflix max)"})
        # Safe-area rough check: very long single lines overflow the
        # subtitle safe area on vertical video and get covered by UI.
        # Display width: CJK chars count double, so 44 units ~= 22 CJK
        # chars or 44 latin chars on one vertical-video subtitle line.
        width = sum(2 if ord(ch) > 0x2E7F else 1 for ch in cue.text)
        if width > max_line_chars:
            issues.append({"cue": i, "kind": "long_line",
                           "detail": f"display width {width} > {max_line_chars}, may overflow safe area"})
        if prev and cue.start < prev.start:
            issues.append({"cue": i, "kind": "out_of_order",
                           "detail": f"starts {prev.start - cue.start:.3f}s before previous start"})
        if i in overlaps:
            earlier, duration = overlaps[i]
            issues.append({"cue": i, "kind": "overlap",
                           "detail": f"overlaps cue {earlier} by {duration:.3f}s"})
        prev = cue
    return issues


def _read_srt(srt: str | Path) -> list[Cue]:
    if not Path(srt).exists():
        raise VidScoopError(f"subtitle file not found: {srt}")
    return parse_srt(Path(srt).read_text(encoding="utf-8-sig"))
