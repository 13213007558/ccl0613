# -*- coding: utf-8 -*-
"""Lightweight tests for the GUI/shared advanced argument wiring.

Gooey is an optional runtime dependency, so these tests exercise the
underlying argparse logic through standard ``argparse.ArgumentParser``
instead of importing ``ffsubsync_gui``.
"""
import argparse

from ffsubsync.constants import (
    DEFAULT_MAX_FRAMERATE_DEVIATION,
    DEFAULT_MIN_SCORE,
    DEFAULT_PARALLEL_WORKERS,
    DEFAULT_QUALITY_MAX_OFFSET_SECONDS,
    DEFAULT_SEGMENT_COUNT,
)
from ffsubsync.ffsubsync import (
    add_cli_only_args,
    add_main_args_for_cli,
    add_shared_advanced_args,
    make_parser,
)


# ---- add_shared_advanced_args on a plain parser --------------------------

def _shared_parser():
    p = argparse.ArgumentParser()
    add_shared_advanced_args(p)
    return p


def test_shared_args_register_all_flags():
    args = _shared_parser().parse_args([])
    expected = {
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
    }
    assert expected.issubset(vars(args).keys())


def test_shared_args_defaults():
    args = _shared_parser().parse_args([])
    assert args.max_duration_seconds is None
    assert args.extract_audio_first is False
    assert args.multi_segment_sync is False
    assert args.segment_count == DEFAULT_SEGMENT_COUNT
    assert args.skip_intro_outro is False
    assert args.parallel_workers == DEFAULT_PARALLEL_WORKERS
    assert args.skip_sync_on_low_quality is False
    assert args.min_score == DEFAULT_MIN_SCORE
    assert args.quality_max_offset_seconds == DEFAULT_QUALITY_MAX_OFFSET_SECONDS
    assert args.max_framerate_deviation == DEFAULT_MAX_FRAMERATE_DEVIATION


def test_shared_args_accept_values():
    args = _shared_parser().parse_args([
        "--max-duration-seconds", "600",
        "--multi-segment-sync",
        "--segment-count", "12",
        "--skip-intro-outro",
        "--parallel-workers", "6",
        "--extract-audio-first",
        "--skip-sync-on-low-quality",
        "--min-score", "50",
        "--quality-max-offset-seconds", "15",
        "--max-framerate-deviation", "0.02",
    ])
    assert args.max_duration_seconds == 600.0
    assert args.multi_segment_sync is True
    assert args.segment_count == 12
    assert args.skip_intro_outro is True
    assert args.parallel_workers == 6
    assert args.extract_audio_first is True
    assert args.skip_sync_on_low_quality is True
    assert args.min_score == 50.0
    assert args.quality_max_offset_seconds == 15.0
    assert args.max_framerate_deviation == 0.02


# ---- CLI parser still includes shared args --------------------------------

def test_cli_parser_has_shared_args():
    args = make_parser().parse_args([
        "movie.mkv",
        "--multi-segment-sync",
        "--max-duration-seconds", "300",
        "--skip-sync-on-low-quality",
    ])
    assert args.multi_segment_sync is True
    assert args.max_duration_seconds == 300.0
    assert args.skip_sync_on_low_quality is True


# ---- add_cli_only_args skips pre-existing args (GUI two-pass scenario) ---

def test_add_cli_only_args_skips_pre_existing_args():
    """Simulate the GUI's two-pass parse: shared args are added first,
    then add_cli_only_args is called and must not crash on duplicates."""
    parser = argparse.ArgumentParser()
    add_main_args_for_cli(parser)
    # GUI adds shared args to its Advanced group before the second pass
    add_shared_advanced_args(parser)
    # This must not raise argparse.ArgumentError on duplicate flags
    add_cli_only_args(parser)
    # All CLI-only args should still be present
    args = parser.parse_args(["movie.mkv", "--encoding", "utf-8", "--gss"])
    assert args.encoding == "utf-8"
    assert args.gss is True
    # And the shared args should still work
    args = parser.parse_args([
        "movie.mkv",
        "--multi-segment-sync",
        "--segment-count", "5",
    ])
    assert args.multi_segment_sync is True
    assert args.segment_count == 5


def test_add_cli_only_args_adds_shared_args_when_not_pre_existing():
    """When the CLI parser doesn't have shared args yet, add_cli_only_args
    should add them."""
    parser = argparse.ArgumentParser()
    add_main_args_for_cli(parser)
    add_cli_only_args(parser)
    args = parser.parse_args([
        "movie.mkv",
        "--max-duration-seconds", "120",
        "--parallel-workers", "8",
    ])
    assert args.max_duration_seconds == 120.0
    assert args.parallel_workers == 8
