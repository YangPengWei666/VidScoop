"""Run with PYTHONPATH=. python3 tests/bench_srt.py from the repository root.

Report median parse time over five calls. Build and validate inputs outside
timeit; compare doubled sizes rather than imposing a machine-specific CI limit.
"""
from statistics import median
from timeit import repeat

from vidscoop.core import parse_srt


def cue_block(second):
    hours, remainder = divmod(second, 3600)
    minutes, seconds = divmod(remainder, 60)
    stamp = f"{hours:02}:{minutes:02}:{seconds:02}"
    return f"{second + 1}\n{stamp},000 --> {stamp},900\nCaption {second}\n\n"


def measure(label, text, count, last_text=None):
    cues = parse_srt(text)
    assert len(cues) == count
    if last_text is not None:
        assert cues[-1].text == last_text
    del cues
    seconds = median(repeat(lambda: parse_srt(text), number=1, repeat=5))
    print(f"{label}: {seconds * 1000:.2f} ms")


if __name__ == "__main__":
    for count in (50_000, 100_000):
        document = "".join(cue_block(second) for second in range(count))
        measure(f"{count:,} cues", document, count, f"Caption {count - 1}")

    for mib in (5, 10):
        size = mib * 1024 * 1024
        caption = "x" * size
        measure(f"{mib} MiB caption", "00:00:00,000 --> 00:00:01,000\n" + caption, 1, caption)
        malformed = "9" * (size // 2) + "-->9:,.9" * (size // 16)
        measure(f"{mib} MiB digits and separators", malformed, 0)
