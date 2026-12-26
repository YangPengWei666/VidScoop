"""Compatibility checks for the original vidscoop.core namespace."""
import __future__
import dataclasses
import pathlib
import pickle
import subprocess
import sys
import tempfile
import unittest
from importlib import import_module
from unittest.mock import patch

from vidscoop import _ffmpeg, analyze, core, probe, qc, report, shots, subtitles


STANDALONE_IMPORT = """\
import os
import sys

def check_effects(event, args):
    if event in ('subprocess.Popen', 'os.system', 'os.mkdir', 'os.remove',
                 'os.rename', 'os.chdir', 'socket.connect'):
        raise AssertionError(event)
    if event == 'open' and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
        raise AssertionError(f'write to {args[0]}')

sys.path.insert(0, sys.argv[1])
sys.addaudithook(check_effects)
__import__(sys.argv[2])
if sys.argv[2] != 'vidscoop.core' and 'vidscoop.core' in sys.modules:
    raise AssertionError('implementation imported the compatibility shim')
print('imported')
"""


class TestCoreImports(unittest.TestCase):
    def test_standalone_imports(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        for module in (_ffmpeg, analyze, probe, qc, report, shots, subtitles, core):
            with self.subTest(module=module.__name__), tempfile.TemporaryDirectory() as work:
                result = subprocess.run(
                    [sys.executable, "-I", "-S", "-B", "-c", STANDALONE_IMPORT,
                     str(root), module.__name__],
                    cwd=work, capture_output=True, text=True, timeout=15,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.stdout, "imported\n")
                self.assertEqual(list(pathlib.Path(work).iterdir()), [])

    def test_wildcard_exports_exclude_private_helpers(self):
        public = [name for name in vars(core) if not name.startswith("_")]
        self.assertCountEqual(core.__all__, public)

    def test_reexports_are_original_objects(self):
        exports = {
            _ffmpeg: ("VidScoopError", "_run"),
            analyze: ("analyze",),
            probe: ("require_ffmpeg", "doctor", "probe"),
            qc: ("PRESETS", "PLATFORM_PRESETS", "platform_issues", "measure_loudness",
                 "detect_silence", "_parse_spans", "detect_black", "detect_freeze",
                 "check", "check_batch"),
            report: ("CONTACT_SHEET_MAX_SHOTS", "contact_sheet_layout", "fmt_time",
                     "write_reports"),
            shots: ("Shot", "parse_scene_times", "parse_scene_scores", "detect_shots",
                    "extract_keyframes", "rhythm_stats"),
            subtitles: ("SUBTITLE_PROFILES", "Cue", "_srt_time", "_srt_timing",
                        "parse_srt", "_read_srt", "assign_cues", "subtitle_issues"),
        }
        for module, names in exports.items():
            for name in names:
                with self.subTest(name=name):
                    self.assertIs(getattr(core, name), getattr(module, name))

    def test_legacy_stdlib_imports(self):
        self.assertIs(core.annotations, __future__.annotations)
        self.assertIs(core.Path, pathlib.Path)
        self.assertIs(core.asdict, dataclasses.asdict)
        self.assertIs(core.dataclass, dataclasses.dataclass)
        self.assertIs(core.field, dataclasses.field)
        for name in ("csv", "html", "json", "re", "shutil", "statistics", "subprocess"):
            with self.subTest(name=name):
                self.assertIs(getattr(core, name), import_module(name))

    def test_dataclass_pickle_paths(self):
        for value, module in ((core.Shot(1, 0.0, 1.0), "vidscoop.shots"),
                              (core.Cue(0.0, 1.0, "hello"), "vidscoop.subtitles")):
            with self.subTest(module=module):
                cls = type(value)
                self.assertEqual(cls.__module__, module)
                with patch.object(cls, "__module__", "vidscoop.core"):
                    legacy = pickle.dumps(value)
                for data in (legacy, pickle.dumps(value)):
                    restored = pickle.loads(data)
                    self.assertIs(type(restored), cls)
                    self.assertEqual(restored, value)


class TestPatchTargets(unittest.TestCase):
    def test_probe_is_looked_up_by_each_workflow(self):
        with patch("vidscoop.core.probe") as legacy:
            for target, workflow, args in (
                ("vidscoop.analyze.probe", core.analyze, ("demo.mp4", "out")),
                ("vidscoop.qc.probe", core.check, ("demo.mp4",)),
            ):
                with self.subTest(target=target), patch(target) as local:
                    local.side_effect = core.VidScoopError("patched probe")
                    with self.assertRaisesRegex(core.VidScoopError, "patched probe"):
                        workflow(*args)
                    local.assert_called_once_with("demo.mp4")
            legacy.assert_not_called()

    def test_runner_is_looked_up_by_each_consumer(self):
        result = subprocess.CompletedProcess([], 0, stdout="{}", stderr="")
        with patch("vidscoop.core._run") as legacy, patch("vidscoop.probe.require_ffmpeg"):
            for target, operation, args in (
                ("vidscoop.probe._run", core.probe, (__file__,)),
                ("vidscoop.shots._run", core.detect_shots, ("demo.mp4", 1.0)),
                ("vidscoop.qc._run", core.measure_loudness, ("demo.mp4",)),
            ):
                with self.subTest(target=target), patch(target, return_value=result) as local:
                    operation(*args)
                    local.assert_called_once()
            legacy.assert_not_called()
