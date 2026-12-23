import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from vidscoop.core import (Shot, analyze, assign_cues, check, parse_scene_times,
                           parse_srt, subtitle_issues)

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


if __name__ == "__main__":
    unittest.main()
