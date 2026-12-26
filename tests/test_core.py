import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from vidscoop import core
from vidscoop.cli import main
from vidscoop.core import (Cue, Shot, VidScoopError, _parse_spans, analyze,
                           assign_cues, check, contact_sheet_layout,
                           parse_scene_times, parse_srt, platform_issues, probe,
                           rhythm_stats, subtitle_issues)

SRT = """1
00:00:00,500 --> 00:00:02,000
第一句台词

2
00:00:02,100 --> 00:00:02,400
闪现

3
00:00:03,000 --> 00:00:04,000
这一句说得特别特别快特别特别快特别特别快特别快
"""


class TestSubtitles(unittest.TestCase):
    def test_parse_srt(self):
        cues = parse_srt(SRT)
        self.assertEqual(len(cues), 3)
        self.assertEqual(cues[0].text, "第一句台词")
        self.assertAlmostEqual(cues[0].start, 0.5)

    def test_issues_flag_flash_and_fast(self):
        kinds = {i["kind"] for i in subtitle_issues(parse_srt(SRT))}
        self.assertIn("flash", kinds)
        self.assertIn("too_fast", kinds)

    def test_assign_cues_to_shots(self):
        shots = [Shot(1, 0.0, 2.5), Shot(2, 2.5, 5.0)]
        assign_cues(shots, parse_srt(SRT))
        self.assertEqual(shots[0].lines, ["第一句台词", "闪现"])
        self.assertEqual(len(shots[1].lines), 1)


class TestRhythmAndIssues(unittest.TestCase):
    def test_rhythm_stats(self):
        shots = [Shot(1, 0.0, 1.0), Shot(2, 1.0, 3.0), Shot(3, 3.0, 9.0)]
        stats = rhythm_stats(shots, 9.0)
        self.assertEqual(stats["shots"], 3)
        self.assertEqual(stats["avg_shot_s"], 3.0)
        self.assertEqual(stats["median_shot_s"], 2.0)
        self.assertEqual(stats["longest_shot"], 3)
        self.assertEqual(stats["cuts_per_minute"], 20.0)
        self.assertEqual(stats["shots_over_5s"], 1)

    def test_long_line_flagged(self):
        cues = parse_srt("1\n00:00:00,000 --> 00:00:03,000\n"
                         "这一行字幕实在是太长了肯定会超出竖屏字幕安全区被界面挡住\n")
        kinds = {i["kind"] for i in subtitle_issues(cues)}
        self.assertIn("long_line", kinds)

    def test_bad_threshold_rejected(self):
        with self.assertRaises(VidScoopError):
            analyze("whatever.mp4", "out", threshold=1.5)

    def test_missing_file_friendly_error(self):
        with self.assertRaises(VidScoopError):
            analyze("/nonexistent/不存在.mp4", "out")


class TestPlatformIssues(unittest.TestCase):
    def test_exact_minimum_passes(self):
        for platform, width, height in (("vertical", 720, 1280), ("horizontal", 1280, 720),
                                        ("square", 1080, 1080)):
            with self.subTest(platform=platform):
                self.assertEqual(platform_issues({"width": width, "height": height}, platform), [])

    def test_wrong_aspect_is_error(self):
        issue, = platform_issues({"width": 2560, "height": 1440}, "vertical")
        self.assertEqual(issue["kind"], "platform_aspect")
        self.assertEqual(issue["severity"], "error")
        self.assertIn("16:9", issue["message"])
        self.assertIn("9:16", issue["message"])

    def test_probe_uses_coded_dimensions_despite_display_rotation(self):
        video = {"codec_type": "video", "width": 1920, "height": 1080,
                 "side_data_list": [{"side_data_type": "Display Matrix", "rotation": 90}]}
        output = subprocess.CompletedProcess([], 0, stdout=json.dumps({"streams": [video]}))
        with patch("vidscoop.core.require_ffmpeg"), patch("vidscoop.core._run", return_value=output):
            info = probe(__file__)
        self.assertEqual((info["width"], info["height"]), (1920, 1080))
        self.assertEqual(platform_issues(info, "horizontal"), [])
        self.assertEqual({issue["kind"] for issue in platform_issues(info, "vertical")},
                         {"platform_aspect", "platform_resolution"})

    def test_odd_dimensions_are_not_rounded(self):
        info = {"width": 1079, "height": 1919}
        self.assertEqual(platform_issues(info, "vertical"), [])
        issues = platform_issues(info, "square")
        self.assertIn("platform_resolution", {issue["kind"] for issue in issues})

    def test_invalid_dimensions_raise_friendly_error(self):
        for info in ({}, {"width": 720}, {"height": 1280}, {"width": None, "height": None},
                     {"width": 0, "height": 1280}, {"width": 720, "height": 0}):
            with self.subTest(info=info):
                with self.assertRaisesRegex(VidScoopError, "positive integer video dimensions"):
                    platform_issues(info, "vertical")
                with patch("vidscoop.core.probe", return_value={"has_audio": False, **info}):
                    with self.assertRaisesRegex(VidScoopError, "positive integer video dimensions"):
                        check("demo.mp4", platform="vertical")

    def test_either_dimension_below_minimum_warns(self):
        for width, height in ((719, 1280), (720, 1279), (360, 640)):
            with self.subTest(width=width, height=height):
                issue, = platform_issues({"width": width, "height": height}, "vertical")
                self.assertEqual(issue["kind"], "platform_resolution")
                self.assertEqual(issue["severity"], "warning")
                self.assertIn(f"{width}x{height}", issue["message"])
                self.assertIn("720x1280", issue["message"])

    def test_relative_tolerance_includes_both_edges(self):
        for platform, height, lower, upper in (("horizontal", 1800, 3136, 3264),
                                               ("vertical", 3200, 1764, 1836)):
            for width in (lower - 1, lower, lower + 1, upper - 1, upper, upper + 1):
                with self.subTest(platform=platform, width=width):
                    issues = platform_issues({"width": width, "height": height}, platform)
                    expected = [] if lower <= width <= upper else ["platform_aspect"]
                    self.assertEqual([issue["kind"] for issue in issues], expected)

    def test_unknown_platform_rejected_before_probe(self):
        message = "unknown platform 'other', choose from .*horizontal.*square.*vertical"
        with self.assertRaisesRegex(VidScoopError, message):
            check("missing.mp4", platform="other")
        with self.assertRaisesRegex(VidScoopError, message):
            platform_issues({}, "other")


class TestPlatformCheck(unittest.TestCase):
    def test_check_help_lists_platform_choices(self):
        with patch("sys.stdout", new_callable=io.StringIO) as output:
            with self.assertRaises(SystemExit) as exit_info:
                main(["check", "--help"])
        self.assertEqual(exit_info.exception.code, 0)
        self.assertIn("--platform {vertical,horizontal,square}", " ".join(output.getvalue().split()))

    def test_check_result_round_trips_through_json(self):
        info = {"width": 1280, "height": 720, "has_audio": False, "duration": 5.0}
        with (patch("vidscoop.core.probe", return_value=info),
              patch("vidscoop.core.detect_black", return_value=[]),
              patch("vidscoop.core.detect_freeze", return_value=[])):
            result = check("demo.mp4", platform="vertical")
        self.assertEqual(len(result["platform_issues"]), 2)
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_cli_combines_presets_and_distinguishes_warnings_from_errors(self):
        loudness = {"integrated_lufs": -23.0, "true_peak_dbtp": -2.0}
        cases = (
            ("vertical", 720, 1280, 0, []),
            ("horizontal", 640, 360, 0, ["platform_resolution"]),
            ("horizontal", 1632, 900, 0, []),
            ("horizontal", 1080, 1080, 1, ["platform_aspect", "platform_resolution"]),
        )
        for platform, width, height, exit_code, kinds in cases:
            info = {"width": width, "height": height, "has_audio": True, "duration": 5.0}
            with (self.subTest(platform=platform, width=width, height=height),
                  patch("vidscoop.core.probe", return_value=info),
                  patch("vidscoop.core.measure_loudness", return_value=loudness),
                  patch("vidscoop.core._run", return_value=subprocess.CompletedProcess([], 0, stderr="")),
                  patch("sys.stdout", new_callable=io.StringIO) as output):
                status = main(["check", "demo.mp4", "--platform", platform,
                               "--preset", "broadcast", "--json"])
                result = json.loads(output.getvalue())
                self.assertEqual(status, exit_code)
                self.assertEqual(result["platform"], platform)
                self.assertEqual(result["preset"], "broadcast")
                findings = result["platform_issues"]
                self.assertCountEqual([issue["kind"] for issue in findings], kinds)
                for severity, bucket in (("error", "problems"), ("warning", "warnings")):
                    messages = [issue["message"] for issue in findings if issue["severity"] == severity]
                    self.assertEqual(result[bucket], messages)

    def test_vertical_tightens_subtitle_safe_area(self):
        info = {"width": 720, "height": 1280, "has_audio": False, "duration": 5.0}
        for lang, text in (("en", "a" * 33), ("zh", "字" * 13)):
            with (self.subTest(lang=lang),
                  patch("vidscoop.core.probe", return_value=info),
                  patch("vidscoop.core._read_srt", return_value=[Cue(0, 3, text)]),
                  patch("vidscoop.core.detect_black", return_value=[]),
                  patch("vidscoop.core.detect_freeze", return_value=[])):
                default = check("demo.mp4", srt="demo.srt", lang=lang)
                self.assertIsNone(default["platform"])
                self.assertTrue(default["ok"])
                vertical = check("demo.mp4", srt="demo.srt", lang=lang, platform="vertical")
                self.assertFalse(vertical["ok"])
                issue, = vertical["subtitle_issues"]
                self.assertEqual(issue["kind"], "long_line")


class TestSceneParse(unittest.TestCase):
    def test_parse_scene_times(self):
        stderr = "x pts_time:1.25 y\nz pts_time:3.5 w\npts_time:0.01"
        self.assertEqual(parse_scene_times(stderr), [1.25, 3.5])

    def test_black_spans_with_and_without_spaces(self):
        stderr = ("[blackdetect] black_start:2 black_end:4 black_duration:2\n"
                  "[blackdetect] black_start: 5.5 black_end: 7 black_duration: 1.5\n")
        self.assertEqual(_parse_spans(stderr, "black_start", "black_end"), [
            {"start": 2.0, "end": 4.0, "duration": 2.0},
            {"start": 5.5, "end": 7.0, "duration": 1.5},
        ])


class TestContactSheetLayout(unittest.TestCase):
    def test_empty_grid_rejected(self):
        with self.assertRaises(VidScoopError):
            contact_sheet_layout(0)

    def test_grid_dimensions(self):
        for count, expected in [(1, (1, 1)), (2, (2, 1)), (6, (3, 2)),
                                (7, (3, 3)), (36, (6, 6)), (37, (6, 7)),
                                (200, (6, 16))]:
            with self.subTest(count=count):
                self.assertEqual(contact_sheet_layout(count), expected)

    def test_shot_limit(self):
        limit = core.CONTACT_SHEET_MAX_SHOTS
        self.assertEqual(contact_sheet_layout(limit - 6), (6, 15))
        for count in (limit - 1, limit, limit + 1, 500):
            with self.subTest(count=count):
                self.assertEqual(contact_sheet_layout(count), (6, 16))

    def test_column_cap(self):
        self.assertEqual(contact_sheet_layout(7, max_cols=2), (2, 4))
        with self.assertRaises(VidScoopError):
            contact_sheet_layout(7, max_cols=0)


class TestContactSheetAnalysis(unittest.TestCase):
    def _analyze(self, out, count, render):
        info = {"path": "demo.mp4", "duration": count * 2.25}
        shots = [Shot(index, (index - 1) * 2.25, index * 2.25,
                      keyframes=[f"frames/{index}-a.jpg", f"frames/{index}-b.jpg"])
                 for index in range(1, count + 1)]
        with (patch.object(core, "probe", return_value=info),
              patch.object(core, "detect_shots", return_value=shots),
              patch.object(core, "extract_keyframes"),
              patch.object(core, "_run", side_effect=render)):
            return analyze(info["path"], out, contact_sheet=True)

    def test_truncates_only_the_sheet(self):
        def render(cmd):
            self.assertIsInstance(cmd, list)
            playlist = Path(cmd[cmd.index("-i") + 1]).read_text(encoding="utf-8")
            self.assertEqual(playlist.count("file "), 96)
            self.assertIn("frames/96-a.jpg", playlist)
            self.assertNotIn("-b.jpg", playlist)
            self.assertIn(f"#3 {core.fmt_time(4.5)}", playlist)
            self.assertIn("fontsize=w/", cmd[cmd.index("-vf") + 1])
            Path(cmd[-1]).write_bytes(b"test image")
            return subprocess.CompletedProcess(cmd, 0)

        for count in (96, 500):
            with self.subTest(count=count), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                result = self._analyze(out, count, render)
                self.assertEqual(result["contact_sheet"], str(out / "contact-sheet.jpg"))
                report = json.loads((out / "shots.json").read_text(encoding="utf-8"))
                self.assertEqual(len(report["shots"]), count)
                if count == 96:
                    self.assertNotIn("warnings", result)
                else:
                    self.assertIn("truncated to the first 96 of 500", result["warnings"][0])

    def test_export_failure_keeps_reports(self):
        def fail_render(cmd):
            Path(cmd[-1]).write_bytes(b"incomplete")
            return subprocess.CompletedProcess(cmd, 1, stderr="simulated failure")

        for failure in (fail_render, OSError("simulated failure")):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                result = self._analyze(out, 2, failure)
                self.assertIsNone(result["contact_sheet"])
                self.assertIn("simulated failure", result["warnings"][0])
                self.assertFalse((out / "contact-sheet.jpg").exists())
                for name in ("shots.json", "shots.csv", "report.md", "report.html"):
                    self.assertGreater((out / name).stat().st_size, 0)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe required")
class TestEndToEnd(unittest.TestCase):
    def test_analyze_and_check_synthetic_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            video = tmp / "demo.mp4"
            # three solid-color segments = three hard cuts, plus a tone
            subprocess.run([
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=360x640:d=2:r=24",
                "-f", "lavfi", "-i", "color=c=white:s=360x640:d=2:r=24",
                "-f", "lavfi", "-i", "color=c=black:s=360x640:d=2:r=24",
                "-f", "lavfi", "-i", "sine=frequency=440:d=6",
                "-filter_complex", "[0][1][2]concat=n=3:v=1:a=0[v]",
                "-map", "[v]", "-map", "3:a", "-shortest", str(video),
            ], capture_output=True, check=True)
            srt = tmp / "demo.srt"
            srt.write_text(SRT, encoding="utf-8")
            result = analyze(video, tmp / "out", srt=srt)
            self.assertGreaterEqual(result["shots"], 3)
            for name in ("shots.json", "shots.csv", "report.md", "report.html"):
                self.assertTrue((tmp / "out" / name).exists(), name)
            self.assertTrue(list((tmp / "out" / "frames").glob("*.jpg")))
            qa = check(video, srt=srt)
            self.assertIn("integrated_lufs", qa["loudness"])
            self.assertTrue(qa["subtitle_issues"])
            self.assertIn("rhythm", result)
            self.assertTrue(qa["black_spans"])

    def _make_two_shot_video(self, video):
        subprocess.run([
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=red:s=360x640:d=2:r=24",
            "-f", "lavfi", "-i", "color=c=white:s=360x640:d=2:r=24",
            "-filter_complex", "[0][1]concat=n=2:v=1:a=0[v]",
            "-map", "[v]", str(video),
        ], capture_output=True, check=True)

    def test_contact_sheet_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "demo.mp4"
            self._make_two_shot_video(video)
            out = Path(tmp) / "导演's 输出 & previews"
            sheet = out / "contact-sheet.jpg"
            args = ["analyze", str(video), "-o", str(out), "--json"]
            with redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main(args), 0)
            self.assertIsNone(json.loads(stdout.getvalue())["contact_sheet"])
            self.assertFalse(sheet.exists())

            with redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main(args + ["--contact-sheet", "--frames-per-shot", "3"]), 0)
            self.assertEqual(json.loads(stdout.getvalue())["contact_sheet"], str(sheet))
            self.assertTrue(sheet.is_file())
            self.assertGreater(sheet.stat().st_size, 0)
            image = core.probe(sheet)
            self.assertEqual((image["width"], image["height"]), (640, 320))

    def test_contact_sheet_mixed_aspects(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "输出 folder"
            (out / "frames").mkdir(parents=True)
            shots = []
            for index, size in enumerate(("360x640", "640x360"), 1):
                frame = f"frames/导演's frame {index}.jpg"
                subprocess.run([
                    "ffmpeg", "-y", "-f", "lavfi", "-i", f"color=white:s={size}",
                    "-frames:v", "1", str(out / frame),
                ], capture_output=True, check=True)
                shots.append(Shot(index, index - 1, index, keyframes=[frame]))
            sheet = out / "contact-sheet.jpg"
            core._write_contact_sheet(shots, sheet)
            pixels = subprocess.run([
                "ffmpeg", "-v", "error", "-i", str(sheet), "-pix_fmt", "gray", "-f", "rawvideo", "-",
            ], capture_output=True, check=True).stdout
            self.assertEqual(len(pixels), 640 * 320)
            portrait_row = pixels[160 * 640:160 * 640 + 320]
            landscape_column = pixels[320 + 280::640]
            for scan in (portrait_row, landscape_column):
                bright = [pos for pos, value in enumerate(scan) if value > 128]
                self.assertEqual(bright, list(range(70, 250)))

    def test_contact_sheet_without_drawtext(self):
        run = core._run

        def without_drawtext(cmd):
            if "-vf" in cmd and "drawtext" in cmd[cmd.index("-vf") + 1]:
                return subprocess.CompletedProcess(cmd, 1, stderr="No such filter: drawtext")
            return run(cmd)

        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "demo.mp4"
            self._make_two_shot_video(video)
            out = Path(tmp) / "out"
            with patch.object(core, "_run", side_effect=without_drawtext):
                result = analyze(video, out, contact_sheet=True)
            self.assertEqual(result["contact_sheet"], str(out / "contact-sheet.jpg"))
            self.assertGreater(Path(result["contact_sheet"]).stat().st_size, 0)
            self.assertTrue(any("without labels" in warning for warning in result["warnings"]))

    def test_chinese_path_no_audio_and_multi_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            video = tmp / "中文路径 参考片.mp4"
            self._make_two_shot_video(video)
            result = analyze(video, tmp / "输出", frames_per_shot=3)
            self.assertGreaterEqual(result["shots"], 2)
            frames = list((tmp / "输出" / "frames").glob("*.jpg"))
            self.assertGreaterEqual(len(frames), 4)
            qa = check(video)
            self.assertTrue(any("no audio" in w for w in qa["warnings"]))


if __name__ == "__main__":
    unittest.main()


class TestSceneScores(unittest.TestCase):
    def test_scores_paired(self):
        from vidscoop.core import parse_scene_scores
        stderr = ("[Parsed_showinfo] n:0 pts_time:1.25\n"
                  "lavfi.scene_score=0.8123\n"
                  "[Parsed_showinfo] n:1 pts_time:3.5\n")
        self.assertEqual(parse_scene_scores(stderr), [(1.25, 0.8123), (3.5, None)])


class TestGoldenStructure(unittest.TestCase):
    def test_shots_json_keys(self):
        import json, tempfile
        from pathlib import Path
        from vidscoop.core import Shot, write_reports
        with tempfile.TemporaryDirectory() as td:
            info = {"path": "x.mp4", "duration": 4.0, "width": 320,
                    "height": 568, "fps": 25.0}
            write_reports(info, [Shot(1, 0.0, 2.0), Shot(2, 2.0, 4.0)],
                          Path(td), threshold=0.3)
            d = json.loads((Path(td) / "shots.json").read_text())
            self.assertEqual(d["method"], "ffmpeg-scene")
            self.assertEqual(d["threshold"], 0.3)
            self.assertIn("rhythm", d)
            self.assertIn("cut_score", d["shots"][0])
