# -*- coding: utf-8 -*-
import argparse

import pytest

from ffsubsync.constants import (
    DEFAULT_MAX_FRAMERATE_DEVIATION,
    DEFAULT_MIN_SCORE,
    DEFAULT_QUALITY_MAX_OFFSET_SECONDS,
)
from ffsubsync.ffsubsync import add_cli_only_args, add_long_video_args, make_parser


# The long-video / remote-media options the GUI now surfaces in its advanced
# settings, shared with the CLI via add_long_video_args.
LONG_VIDEO_DESTS = [
    "max_duration_seconds",
    "extract_audio_first",
    "multi_segment_sync",
    "segment_count",
    "skip_intro_outro",
    "parallel_workers",
    "skip_sync_on_low_quality",
    "min_score",
    "quality_max_offset_seconds",
    "max_framerate_deviation",
]


def _bare_parser_with_long_video_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("reference", nargs="?")
    add_long_video_args(parser)
    return parser


def test_add_long_video_args_constructs_with_expected_defaults():
    args = _bare_parser_with_long_video_args().parse_args(["movie.mkv"])
    assert args.max_duration_seconds is None
    assert args.extract_audio_first is False
    assert args.multi_segment_sync is False
    assert args.segment_count == 8
    assert args.skip_intro_outro is False
    assert args.parallel_workers == 4
    assert args.skip_sync_on_low_quality is False
    assert args.min_score == DEFAULT_MIN_SCORE
    assert args.quality_max_offset_seconds == DEFAULT_QUALITY_MAX_OFFSET_SECONDS
    assert args.max_framerate_deviation == DEFAULT_MAX_FRAMERATE_DEVIATION


def test_add_long_video_args_parses_supplied_values():
    args = _bare_parser_with_long_video_args().parse_args(
        [
            "movie.mkv",
            "--max-duration-seconds", "600",
            "--extract-audio-first",
            "--multi-segment-sync",
            "--segment-count", "12",
            "--skip-intro-outro",
            "--parallel-workers", "6",
            "--skip-sync-on-low-quality",
            "--min-score", "5",
            "--quality-max-offset-seconds", "15",
            "--max-framerate-deviation", "0.05",
        ]
    )
    assert args.max_duration_seconds == 600.0
    assert args.extract_audio_first is True
    assert args.multi_segment_sync is True
    assert args.segment_count == 12
    assert args.skip_intro_outro is True
    assert args.parallel_workers == 6
    assert args.skip_sync_on_low_quality is True
    assert args.min_score == 5.0
    assert args.quality_max_offset_seconds == 15.0
    assert args.max_framerate_deviation == 0.05


def test_add_long_video_args_works_on_argument_group():
    # Mirrors how the Gooey GUI adds these to its "Advanced" argument group.
    parser = argparse.ArgumentParser()
    parser.add_argument("reference", nargs="?")
    advanced = parser.add_argument_group("Advanced")
    add_long_video_args(advanced)
    args = parser.parse_args(["movie.mkv", "--multi-segment-sync"])
    assert args.multi_segment_sync is True
    for dest in LONG_VIDEO_DESTS:
        assert hasattr(args, dest)


def test_gui_advanced_sequence_has_no_conflict_with_cli_only_args():
    # The GUI populates its Advanced group, then main() calls add_cli_only_args
    # on the same parser. The shared long-video options must not collide with
    # anything add_cli_only_args still registers (it would raise otherwise).
    parser = argparse.ArgumentParser()
    parser.add_argument("reference", nargs="?")
    advanced = parser.add_argument_group("Advanced")
    add_long_video_args(advanced)
    add_cli_only_args(parser)
    args = parser.parse_args(["movie.mkv"])
    for dest in LONG_VIDEO_DESTS:
        assert hasattr(args, dest)


def test_cli_make_parser_still_exposes_long_video_args():
    args = make_parser().parse_args(["movie.mkv"])
    for dest in LONG_VIDEO_DESTS:
        assert hasattr(args, dest)


def test_gui_module_wires_in_shared_long_video_args():
    pytest.importorskip("gooey")  # GUI-only dependency; skip where unavailable
    import ffsubsync.ffsubsync_gui as gui

    assert gui.add_long_video_args is add_long_video_args
