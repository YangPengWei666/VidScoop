import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from vidscoop.core import (Shot, VidScoopError, analyze, assign_cues, check,
                           parse_scene_times, parse_srt, rhythm_stats,
                           subtitle_issues)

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


class TestSceneParse(unittest.TestCase):
    def test_parse_scene_times(self):
        stderr = "x pts_time:1.25 y\nz pts_time:3.5 w\npts_time:0.01"
        self.assertEqual(parse_scene_times(stderr), [1.25, 3.5])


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
            self.assertIn("black_spans", qa)

    def test_chinese_path_no_audio_and_multi_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            video = tmp / "中文路径 参考片.mp4"
            subprocess.run([
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "color=c=red:s=360x640:d=2:r=24",
                "-f", "lavfi", "-i", "color=c=white:s=360x640:d=2:r=24",
                "-filter_complex", "[0][1]concat=n=2:v=1:a=0[v]",
                "-map", "[v]", str(video),
            ], capture_output=True, check=True)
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
