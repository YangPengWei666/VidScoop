import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import call, patch

from vidscoop.cli import _batch_table_rows, main
from vidscoop.core import VidScoopError, check_batch


class TestCheckBatch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        checker = patch("vidscoop.core.check", return_value={"ok": True, "problems": []})
        self.check = checker.start()
        self.addCleanup(checker.stop)

    def run_cli(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["check-batch", str(self.root), *args])
        return code, output.getvalue()

    def test_sorted_results_and_isolated_errors(self):
        for name in ("04.mp4", "02.mp4", "03.mp4", "01.mp4"):
            (self.root / name).touch()
        self.check.side_effect = [
            {"ok": False, "problems": ["loudness", "aspect"]},
            VidScoopError("corrupt video"),
            ValueError("bad subtitle time"),
            {"ok": True, "problems": [], "warnings": ["no audio"]},
        ]
        self.assertEqual(check_batch(self.root), {
            "directory": str(self.root), "total": 4, "passed": 1, "failed": 1, "errors": 2,
            "results": [
                {"file": "01.mp4", "ok": False, "issues_count": 2},
                {"file": "02.mp4", "ok": False, "error": "corrupt video"},
                {"file": "03.mp4", "ok": False, "error": "bad subtitle time"},
                {"file": "04.mp4", "ok": True, "issues_count": 0},
            ],
        })

    def test_empty_directory(self):
        self.assertEqual(check_batch(self.root), {
            "directory": str(self.root), "total": 0, "passed": 0, "failed": 0,
            "errors": 0, "results": [],
        })
        self.check.assert_not_called()

    def test_missing_directory_is_not_an_empty_batch(self):
        with self.assertRaisesRegex(VidScoopError, "not a directory"):
            check_batch(self.root / "missing")

    def test_invalid_options_fail_before_discovery(self):
        (self.root / "episode.mp4").touch()
        with patch.object(Path, "glob") as glob:
            for options, message in [
                ({"preset": "bad"}, "unknown preset 'bad', choose from ['broadcast', 'streaming', 'web']"),
                ({"lang": "bad"}, "unknown lang 'bad', choose from ['en', 'zh']"),
                ({"platform": "bad"}, "unknown platform 'bad', choose from ['horizontal', 'square', 'vertical']"),
                ({"typo": 1}, "check() got an unexpected keyword argument 'typo'"),
            ]:
                with self.subTest(options=options):
                    with self.assertRaises(VidScoopError) as caught:
                        check_batch(self.root, **options)
                    self.assertEqual(str(caught.exception), message)
            glob.assert_not_called()
        self.check.assert_not_called()

    def test_symlink_uses_first_sorted_match_and_its_sidecar(self):
        season = self.root / "season"
        season.mkdir()
        original = season / "original.mp4"
        original.touch()
        alias = self.root / "alias.mp4"
        try:
            alias.symlink_to(original)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"symlinks unavailable: {exc}")
        sidecar = alias.with_suffix(".srt")
        sidecar.touch()
        batch = check_batch(self.root, pattern="**/*.mp4", recursive=True)
        self.assertEqual(batch["total"], 1)
        self.assertEqual(batch["results"][0]["file"], "alias.mp4")
        self.check.assert_called_once_with(alias, srt=sidecar)

    def test_overlapping_glob_does_not_retry_an_error(self):
        video = self.root / "corrupt.mp4"
        video.touch()
        self.check.side_effect = VidScoopError("unreadable")
        with patch.object(Path, "rglob", return_value=[video, video]):
            batch = check_batch(self.root, pattern="**/*.mp4", recursive=True)
        self.assertEqual(batch["total"], 1)
        self.assertEqual(batch["errors"], 1)
        self.check.assert_called_once_with(video)

    def test_dot_files_and_directories_are_skipped(self):
        (self.root / ".draft.mp4").touch()
        hidden = self.root / "season" / ".cache"
        hidden.mkdir(parents=True)
        (hidden / "episode.mp4").touch()
        visible = self.root / "episode.mp4"
        visible.touch()
        batch = check_batch(self.root, recursive=True)
        self.assertEqual(batch["total"], 1)
        self.assertEqual(check_batch(self.root, pattern=".*.mp4")["total"], 0)
        self.check.assert_called_once_with(visible)

    def test_wildcard_counts_non_videos_as_errors_and_continues(self):
        for name in ("audio.m4a", "notes.txt", "video.mov"):
            (self.root / name).touch()
        self.check.side_effect = [
            {"ok": False, "media": {"width": None}, "problems": ["no video stream found"]},
            VidScoopError("ffprobe could not read notes.txt"),
            {"ok": True, "media": {"width": 1920}, "problems": []},
        ]
        batch = check_batch(self.root, pattern="*")
        self.assertEqual((batch["passed"], batch["failed"], batch["errors"]), (1, 0, 2))
        self.assertEqual(batch["results"], [
            {"file": "audio.m4a", "ok": False, "error": "no video stream found"},
            {"file": "notes.txt", "ok": False, "error": "ffprobe could not read notes.txt"},
            {"file": "video.mov", "ok": True, "issues_count": 0},
        ])

    def test_pattern_recursion_and_files_only(self):
        season = self.root / "season"
        season.mkdir()
        (self.root / "folder.mp4").mkdir()
        (self.root / "episode.mp4").touch()
        (season / "episode.mp4").touch()
        (season / "extra.mov").touch()
        self.assertEqual([row["file"] for row in check_batch(self.root)["results"]],
                         ["episode.mp4"])
        nested = check_batch(self.root, recursive=True)
        self.assertEqual([row["file"] for row in nested["results"]],
                         ["episode.mp4", str(Path("season") / "episode.mp4")])
        movies = check_batch(self.root, pattern="*.mov", recursive=True)
        self.assertEqual([row["file"] for row in movies["results"]],
                         [str(Path("season") / "extra.mov")])

    def test_sidecar_is_local_to_each_video_and_preserves_options(self):
        first = self.root / "episode.01.mp4"
        second = self.root / "episode.02.mp4"
        sidecar = self.root / "episode.01.srt"
        for path in (first, second, sidecar):
            path.touch()
        check_batch(self.root, preset="broadcast", lang="zh")
        self.assertEqual(self.check.call_args_list, [
            call(first, srt=sidecar, preset="broadcast", lang="zh"),
            call(second, preset="broadcast", lang="zh"),
        ])

    def test_cli_json_all_pass(self):
        season = self.root / "season"
        season.mkdir()
        video = season / "episode.mov"
        video.touch()
        (self.root / "skip.mp4").touch()
        code, output = self.run_cli("--json", "--pattern", "*.mov", "--recursive",
                                    "--preset", "streaming", "--platform", "vertical")
        self.assertEqual(code, 0)
        self.check.assert_called_once_with(video, preset="streaming", platform="vertical")
        self.assertEqual(json.loads(output), {
            "directory": str(self.root), "total": 1, "passed": 1, "failed": 0, "errors": 0,
            "results": [{"file": str(video.relative_to(self.root)), "ok": True, "issues_count": 0}],
        })

    def test_cli_table_and_exit_on_failure_or_error(self):
        (self.root / "first.mp4").touch()
        (self.root / "second.mp4").touch()
        for outcome, expected_row, totals in [
            ({"ok": False, "problems": ["aspect"]}, "FAIL 1", "Failed: 1 Errors: 0"),
            (VidScoopError("corrupt"), "ERROR - corrupt", "Failed: 0 Errors: 1"),
        ]:
            with self.subTest(outcome=outcome):
                self.check.side_effect = [{"ok": True, "problems": []}, outcome]
                code, output = self.run_cli()
                self.assertEqual(code, 1)
                lines = [" ".join(line.split()) for line in output.splitlines()]
                self.assertEqual(lines, ["File Status Issues", "first.mp4 PASS 0",
                                         f"second.mp4 {expected_row}", f"Total: 2 Passed: 1 {totals}"])

    def test_cli_no_matches_is_not_success(self):
        (self.root / "skip.mov").touch()
        code, output = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("No files matched", output)
        code, output = self.run_cli("--json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output)["results"], [])
        self.check.assert_not_called()

    def test_large_batch_caps_table_but_not_json(self):
        names = [f"{index:02d}.mp4" for index in range(23)]
        for name in names:
            (self.root / name).touch()
        outcomes = [{"ok": True, "problems": []}] * 21 + [
            {"ok": False, "problems": ["aspect"]}, VidScoopError("bad\nfile"),
        ]
        self.check.side_effect = outcomes
        code, output = self.run_cli()
        self.assertEqual(code, 1)
        lines = [" ".join(line.split()) for line in output.splitlines()]
        self.assertEqual(lines[1:3], ["21.mp4 FAIL 1", "22.mp4 ERROR - bad file"])
        self.assertEqual(lines[3:-2], [f"{name} PASS 0" for name in names[:18]])
        self.assertIn("Showing 20 of 23 files", lines[-2])
        self.assertEqual(lines[-1], "Total: 23 Passed: 21 Failed: 1 Errors: 1")

        self.check.side_effect = outcomes
        code, output = self.run_cli("--json")
        self.assertEqual(code, 1)
        batch = json.loads(output)
        self.assertEqual([row["file"] for row in batch["results"]], names)
        self.assertEqual(batch["results"][-1]["error"], "bad\nfile")


class TestBatchTableRows(unittest.TestCase):
    def test_small_batch_preserves_order_and_capped_batch_prioritizes_problems(self):
        passed = {"file": "a", "ok": True}
        error = {"file": "b", "ok": False, "error": "bad"}
        failed = {"file": "c", "ok": False}
        rows = [passed, error, failed]
        self.assertEqual(_batch_table_rows(rows, limit=3), [passed, error, failed])
        self.assertEqual(_batch_table_rows(rows, limit=2), [error, failed])
        self.assertEqual(_batch_table_rows(rows, limit=1), [error])
        self.assertEqual(rows, [passed, error, failed])

    def test_all_passes_are_also_capped(self):
        rows = [{"file": name, "ok": True} for name in ("a", "b", "c")]
        self.assertEqual(_batch_table_rows(rows, limit=2), rows[:2])
