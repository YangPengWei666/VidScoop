"""Deterministic SRT properties. Both generators restart at seed 0x535254 (SRT).
Replay a case by running the named test through its zero-based subtest number.

Parsing any str is best effort: no exceptions, only finite nonnegative times,
and a bad block cannot hide the next cue. Valid timings produce one cue each
in file order, including empty, overlapping, zero-length and reversed cues.
QA flags bad durations and backwards starts by 1-based file position. A cue
overlaps if it shares positive time with any earlier entry in the file.

A leading BOM, line endings, index values and separator counts don't affect
the cues. Blank lines end a cue; a timing line can also start the next one
without a blank. In that case a decimal line just before it is the index.
Otherwise keep numeric text, literal arrows, tags, NUL and Unicode, replacing
unpaired surrogates with U+FFFD. Strip each body line and join with a space,
preserving whitespace within lines. Parsing the same input twice is identical.
"""
import json
import math
import random
import unittest
from dataclasses import asdict

from vidscoop.core import Cue, Shot, assign_cues, parse_srt, subtitle_issues


SEED = 0x535254


def timestamp(milliseconds, rng):
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, fraction = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02}{rng.choice(',.')}{fraction:03}"


def document(rng):
    newline = rng.choice(("\n", "\r\n", "\r"))
    lines = []
    expected = []
    start = end = 0
    for position in range(1, rng.randint(1, 8) + 1):
        lines.extend([""] * rng.randrange(4))
        index = rng.choice((None, position, 1, 10 - position))
        if index is not None:
            lines.append(str(index))

        fresh = rng.choice((0, 1, 100, 1234)) * 3_600_000 + rng.randrange(3_600_000)
        start = rng.choice((fresh, max(0, start - 500), max(0, end - 1), end + 1))
        end = max(0, start + rng.choice((-500, 0, 1, 999, 2500, 8000)))
        lines.append(f"{timestamp(start, rng)} --> {timestamp(end, rng)}")
        body = rng.choice(((), ("a  b",), ("<i>hi</i>", "世界 👋"), ("a --> b",),
                           ("42", "次"), ("café", "🧑‍🚀")))
        if rng.randrange(128) == 0:
            body = ("字" * 100_000,)
        lines.extend(body)
        expected.append(Cue(start / 1000, end / 1000, " ".join(body)))

    prefix = rng.choice(("", "\ufeff"))
    padded = [line + rng.choice(("", " ", "\t ")) for line in lines]
    return prefix + newline.join(padded) + rng.choice(("", newline)), expected


class TestSrtProperties(unittest.TestCase):
    def test_mutated_documents(self):
        rng = random.Random(SEED)
        for case in range(300):
            text, expected = document(rng)
            with self.subTest(case=case):
                cues = parse_srt(text)
                self.assertEqual(cues, expected)
                self.assertEqual(parse_srt(text), cues)
                issues = subtitle_issues(cues)
                bad = [pos for pos, cue in enumerate(expected, 1) if cue.end <= cue.start]
                backwards = [pos for pos, (prev, cue) in enumerate(zip(expected, expected[1:]), 2)
                             if cue.start < prev.start]
                overlaps = [pos for pos, cue in enumerate(expected, 1)
                            if any(max(prev.start, cue.start) < min(prev.end, cue.end)
                                   for prev in expected[:pos - 1])]
                self.assertEqual(bad, [item["cue"] for item in issues if item["kind"] == "bad_duration"])
                self.assertEqual(backwards, [item["cue"] for item in issues if item["kind"] == "out_of_order"])
                self.assertEqual(overlaps, [item["cue"] for item in issues if item["kind"] == "overlap"])

    def test_damaged_input_and_recovery(self):
        rng = random.Random(SEED)
        marker = "00:00:00,000 --> 00:00:01,000\nok"
        fragments = ("-->", "-->-->", "", "\n", "\r", "\r\n", "\ufeff", "\0", "\ud800",
                     "字", " ", "-", "00:00:00,000", "0:60:00.000", "9" * 5000, marker)
        for case in range(500):
            text = "".join(rng.choices(fragments, k=rng.randrange(24)))
            with self.subTest(case=case):
                cues = parse_srt(text)
                self.assertEqual(parse_srt(text), cues)
                for cue in cues:
                    for value in (cue.start, cue.end):
                        self.assertTrue(math.isfinite(value) and value >= 0)
                    self.assertEqual(cue.text, cue.text.strip())
                self.assertEqual(parse_srt(text + "\n\n" + marker), cues + [Cue(0, 1, "ok")])


class TestSrtConsumers(unittest.TestCase):
    def test_nested_overlaps_across_a_cut(self):
        cues = parse_srt("00:00:00,000 --> 00:00:06,000\nlong\n\n"
                         "00:00:01,000 --> 00:00:02,000\nfirst\n\n"
                         "00:00:03,000 --> 00:00:05,000\nsecond")
        shots = [Shot(1, 0, 3), Shot(2, 3, 6)]
        assign_cues(shots, cues)
        self.assertEqual([shot.lines for shot in shots], [["first"], ["long", "second"]])
        self.assertEqual([(item["cue"], item["kind"]) for item in subtitle_issues(cues)],
                         [(2, "overlap"), (3, "overlap")])

    def test_disjoint_backwards_cues_keep_file_order_in_each_shot(self):
        cues = parse_srt("00:00:04,000 --> 00:00:05,000\nlate\n\n"
                         "00:00:02,000 --> 00:00:03,000\nmiddle\n\n"
                         "00:00:00,000 --> 00:00:02,000\nearly")
        shots = [Shot(1, 0, 2), Shot(2, 2, 5)]
        assign_cues(shots, cues)
        self.assertEqual([shot.lines for shot in shots], [["early"], ["late", "middle"]])
        self.assertEqual([(item["cue"], item["kind"]) for item in subtitle_issues(cues)],
                         [(2, "out_of_order"), (3, "out_of_order")])

    def test_backwards_overlap_flags_later_file_entry(self):
        cues = parse_srt("00:00:03,000 --> 00:00:05,000\na\n\n"
                         "00:00:02,000 --> 00:00:04,000\nb")
        shots = [Shot(1, 0, 4), Shot(2, 4, 5)]
        assign_cues(shots, cues)
        self.assertEqual([shot.lines for shot in shots], [["b"], ["a"]])
        self.assertCountEqual([(item["cue"], item["kind"]) for item in subtitle_issues(cues)],
                              [(2, "out_of_order"), (2, "overlap")])

    def test_only_final_endpoint_is_inclusive_not_gaps(self):
        cues = parse_srt("00:00:00,000 --> 00:00:01,000\nbefore\n\n"
                         "00:00:02,000 --> 00:00:03,000\ngap\n\n"
                         "00:00:03,000 --> 00:00:05,000\nend")
        shots = [Shot(1, 1, 2), Shot(2, 3, 4)]
        assign_cues(shots, cues)
        self.assertEqual([shot.lines for shot in shots], [[], ["end"]])

    def test_surrogates_and_nul_round_trip_through_utf8_json(self):
        cues = parse_srt("00:00:00,000 --> 00:00:01,000\n\ud800x\udc00\0\ud83d\ude00界")
        shots = [Shot(1, 0, 1)]
        assign_cues(shots, cues)
        payload = {"cues": [asdict(cue) for cue in cues], "shots": [asdict(shots[0])],
                   "subtitle_issues": subtitle_issues(cues)}
        for ascii_only in (True, False):
            encoded = json.dumps(payload, ensure_ascii=ascii_only).encode("utf-8")
            self.assertEqual(json.loads(encoded), payload)
        self.assertEqual(shots[0].lines, ["\ufffdx\ufffd\0😀界"])


class TestSrtRegressions(unittest.TestCase):
    def test_bom_before_index(self):
        self.assertEqual(parse_srt("\ufeff1\n00:00:00,000-->00:00:00,000"), [Cue(0, 0, "")])

    def test_bom_before_unindexed_timing(self):
        self.assertEqual(parse_srt("\ufeff00:00:00,000-->00:00:00,000"), [Cue(0, 0, "")])

    def test_cr_only_separator(self):
        text = "00:00:00,000-->00:00:00,000\r\r00:00:00,000-->00:00:00,000"
        self.assertEqual(parse_srt(text), [Cue(0, 0, ""), Cue(0, 0, "")])

    def test_adjacent_unindexed_timings(self):
        text = "00:00:00,000-->00:00:01,000\n00:00:00,000-->00:00:00,000"
        self.assertEqual(parse_srt(text), [Cue(0, 1, ""), Cue(0, 0, "")])

    def test_index_without_blank_does_not_leak_into_body(self):
        text = "00:00:00,000-->00:00:00,000\n1\n00:00:00,000-->00:00:00,000"
        self.assertEqual(parse_srt(text), [Cue(0, 0, ""), Cue(0, 0, "")])

    def test_numeric_caption(self):
        self.assertEqual(parse_srt("00:00:00,000-->00:00:00,000\n1"), [Cue(0, 0, "1")])

    def test_literal_arrow_caption(self):
        self.assertEqual(parse_srt("00:00:00,000-->00:00:00,000\n-->"), [Cue(0, 0, "-->")])

    def test_multiline_padding(self):
        self.assertEqual(parse_srt("00:00:00,000-->00:00:00,000\nx \ny"), [Cue(0, 0, "x y")])

    def test_preamble_is_not_caption_text(self):
        self.assertEqual(parse_srt("x\n00:00:00,000-->00:00:00,000"), [Cue(0, 0, "")])

    def test_missing_timestamp(self):
        self.assertEqual(parse_srt("-->"), [])

    def test_extra_arrow(self):
        self.assertEqual(parse_srt("-->-->"), [])

    def test_extra_timestamp_fields(self):
        self.assertEqual(parse_srt(":::-->"), [])

    def test_nonnumeric_field(self):
        self.assertEqual(parse_srt("x:00:00,000-->00:00:00,000"), [])

    def test_negative_timestamp(self):
        self.assertEqual(parse_srt("-1:00:00,000-->00:00:00,000"), [])

    def test_out_of_range_clock_fields(self):
        self.assertEqual(parse_srt("00:60:00,000-->00:00:00,000"), [])
        self.assertEqual(parse_srt("00:00:00,000-->00:00:60,000"), [])

    def test_malformed_milliseconds(self):
        self.assertEqual(parse_srt("00:00:00,1-->00:00:00,000"), [])

    def test_hours_overflow_float(self):
        self.assertEqual(parse_srt("5" + "0" * 304 + ":00:00,000-->00:00:00,000"), [])

    def test_hours_exceed_integer_conversion_limit(self):
        self.assertEqual(parse_srt("1" * 4301 + ":00:00,000-->00:00:00,000"), [])
