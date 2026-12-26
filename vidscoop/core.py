"""Compatibility imports for the original VidScoop API, including stdlib names.

These are aliases, not proxies. Patch collaborators where they are used
(e.g. vidscoop.analyze.probe); see CONTRIBUTING.md for the lookup sites.
"""
from __future__ import annotations

import csv
import html
import json
import re
import shutil
import statistics
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ._ffmpeg import VidScoopError, _run as _run
from .analyze import analyze
from .probe import doctor, probe, require_ffmpeg
from .qc import (PLATFORM_PRESETS, PRESETS, _parse_spans as _parse_spans,
                 _validate_check_options as _validate_check_options,
                 _validate_platform as _validate_platform, check, check_batch,
                 detect_black, detect_freeze, detect_silence, measure_loudness,
                 platform_issues)
from .report import (CONTACT_SHEET_MAX_SHOTS, _write_contact_sheet as _write_contact_sheet,
                     contact_sheet_layout, fmt_time, write_reports)
from .shots import (Shot, detect_shots, extract_keyframes, parse_scene_scores,
                    parse_scene_times, rhythm_stats)
from .subtitles import (SUBTITLE_PROFILES, Cue, _cue_overlaps as _cue_overlaps,
                        _read_srt as _read_srt, _srt_time as _srt_time,
                        _srt_timing as _srt_timing, assign_cues, parse_srt,
                        subtitle_issues)

__all__ = [
    "annotations", "csv", "html", "json", "re", "shutil", "statistics", "subprocess",
    "asdict", "dataclass", "field", "Path",
    "VidScoopError", "require_ffmpeg", "doctor", "probe",
    "Shot", "parse_scene_times", "parse_scene_scores", "detect_shots",
    "extract_keyframes", "rhythm_stats",
    "Cue", "parse_srt", "assign_cues", "PRESETS", "PLATFORM_PRESETS",
    "SUBTITLE_PROFILES", "subtitle_issues", "platform_issues",
    "measure_loudness", "detect_silence", "detect_black", "detect_freeze",
    "CONTACT_SHEET_MAX_SHOTS", "contact_sheet_layout",
    "fmt_time", "write_reports", "analyze", "check", "check_batch",
]
