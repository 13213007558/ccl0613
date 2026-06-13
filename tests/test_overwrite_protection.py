# -*- coding: utf-8 -*-
"""Safe overwrite protection: existing sync outputs are not silently clobbered.

Covers the pure decision helper, CLI parsing of the force flag, and the
behavioral skip/overwrite in ``try_sync`` for auto-detected inputs, multiple
inputs, and an explicit output path.
"""
import argparse
import logging
import types

import numpy as np
import pytest

from ffsubsync import ffsubsync
from ffsubsync.constants import SAMPLE_RATE
from ffsubsync.ffsubsync import _should_skip_existing_output
from ffsubsync.subtitle_parser import GenericSubtitleParser

# input subtitles whose first cue starts at 10s; a forced sync shifts it to 15s
SRT = """1
00:00:10,000 --> 00:00:11,000
Hello

2
00:00:20,000 --> 00:00:21,000
World
"""

# distinctive content pre-seeded into an existing output; survives iff skipped
SENTINEL = "PRE-EXISTING OUTPUT -- DO NOT OVERWRITE\n"


# ---- pure decision logic -------------------------------------------------

def _ns(**kwargs):
    kwargs.setdefault("overwrite_input", False)
    return argparse.Namespace(**kwargs)


def test_skip_is_false_for_stdout():
    # srtout=None means stdout; there is nothing on disk to protect
    assert _should_skip_existing_output(_ns(), None) is False


def test_skip_is_false_when_output_absent(tmp_path):
    assert _should_skip_existing_output(_ns(), str(tmp_path / "out.srt")) is False


def test_skip_is_true_for_existing_output(tmp_path):
    out = tmp_path / "out.srt"
    out.write_text(SENTINEL)
    assert _should_skip_existing_output(_ns(), str(out)) is True


def test_no_skip_when_overwrite_input(tmp_path):
    out = tmp_path / "out.srt"
    out.write_text(SENTINEL)
    assert _should_skip_existing_output(_ns(overwrite_input=True), str(out)) is False


def test_no_skip_when_overwrite_output(tmp_path):
    out = tmp_path / "out.srt"
    out.write_text(SENTINEL)
    assert (
        _should_skip_existing_output(_ns(overwrite_output=True), str(out)) is False
    )


# ---- CLI parsing ---------------------------------------------------------

def test_cli_overwrite_output_flag_parses():
    args = ffsubsync.make_parser().parse_args(["movie.mkv", "--overwrite-output"])
    assert args.overwrite_output is True


def test_cli_overwrite_output_defaults_false():
    args = ffsubsync.make_parser().parse_args(["movie.mkv"])
    assert args.overwrite_output is False


# ---- behavioral: skip vs overwrite in try_sync ---------------------------

def _fake_aligner(score, offset_samples):
    class _Fake:
        def __init__(self, *a, **k):
            pass

        def fit_transform(self, refstring, subpipes):
            return (score, offset_samples), subpipes[0]

    return _Fake


def _run_try_sync(args, monkeypatch, *, score=500.0, offset_seconds=5.0):
    args.skip_infer_framerate_ratio = True  # SimpleNamespace ref pipe isn't indexable
    monkeypatch.setattr(
        ffsubsync,
        "MaxScoreAligner",
        _fake_aligner(score, int(offset_seconds * SAMPLE_RATE)),
    )
    reference_pipe = types.SimpleNamespace(transform=lambda _: np.zeros(10))
    result = {"retval": 0}
    ok = ffsubsync.try_sync(args, reference_pipe, result)
    return ok, result


def _first_start_seconds(path):
    parser = GenericSubtitleParser()
    parser.fit(str(path))
    return list(parser.subs_)[0].start.total_seconds()


def _explicit_args(tmp_path, srtout, **overrides):
    srtin = tmp_path / "in.srt"
    srtin.write_text(SRT)
    args = ffsubsync.make_parser().parse_args(
        ["ref.mkv", "-i", str(srtin), "-o", str(srtout)]
    )
    for key, value in overrides.items():
        setattr(args, key, value)
    return args


def _auto_args(tmp_path, names, **overrides):
    """Args mimicking auto-detection: each input syncs to <name>.synced.srt."""
    paths = []
    for name in names:
        p = tmp_path / name
        p.write_text(SRT)
        paths.append(str(p))
    args = ffsubsync.make_parser().parse_args(["ref.mkv"])
    args.srtin = paths
    args.auto_srtout = True
    for key, value in overrides.items():
        setattr(args, key, value)
    return args, paths


# explicit output path -----------------------------------------------------

def test_explicit_output_existing_is_skipped(tmp_path, monkeypatch, caplog):
    srtout = tmp_path / "out.srt"
    srtout.write_text(SENTINEL)
    args = _explicit_args(tmp_path, srtout)
    with caplog.at_level(logging.WARNING):
        ok, _ = _run_try_sync(args, monkeypatch)
    assert ok is True  # skipping a pre-existing file is not a failure
    assert srtout.read_text() == SENTINEL  # left untouched
    assert "already exists" in caplog.text


def test_explicit_output_overwritten_with_flag(tmp_path, monkeypatch):
    srtout = tmp_path / "out.srt"
    srtout.write_text(SENTINEL)
    args = _explicit_args(tmp_path, srtout, overwrite_output=True)
    ok, _ = _run_try_sync(args, monkeypatch)
    assert ok is True
    assert SENTINEL not in srtout.read_text()
    assert _first_start_seconds(srtout) == pytest.approx(15.0)  # synced (+5s)


# auto-detection -----------------------------------------------------------

def test_autodetect_existing_synced_is_skipped(tmp_path, monkeypatch):
    args, paths = _auto_args(tmp_path, ["in.srt"])
    synced = tmp_path / "in.synced.srt"
    synced.write_text(SENTINEL)
    ok, _ = _run_try_sync(args, monkeypatch)
    assert ok is True
    assert synced.read_text() == SENTINEL  # left untouched


def test_autodetect_writes_synced_when_absent(tmp_path, monkeypatch):
    args, paths = _auto_args(tmp_path, ["in.srt"])
    synced = tmp_path / "in.synced.srt"
    assert not synced.exists()
    ok, _ = _run_try_sync(args, monkeypatch)
    assert ok is True
    assert synced.exists()
    assert _first_start_seconds(synced) == pytest.approx(15.0)


def test_autodetect_existing_synced_overwritten_with_flag(tmp_path, monkeypatch):
    args, paths = _auto_args(tmp_path, ["in.srt"], overwrite_output=True)
    synced = tmp_path / "in.synced.srt"
    synced.write_text(SENTINEL)
    ok, _ = _run_try_sync(args, monkeypatch)
    assert ok is True
    assert SENTINEL not in synced.read_text()
    assert _first_start_seconds(synced) == pytest.approx(15.0)


# multiple inputs ----------------------------------------------------------

def test_multiple_inputs_skip_only_existing(tmp_path, monkeypatch):
    args, paths = _auto_args(tmp_path, ["a.srt", "b.srt"])
    a_synced = tmp_path / "a.synced.srt"
    b_synced = tmp_path / "b.synced.srt"
    a_synced.write_text(SENTINEL)  # already produced on a previous run
    ok, _ = _run_try_sync(args, monkeypatch)
    assert ok is True
    assert a_synced.read_text() == SENTINEL  # skipped, untouched
    assert b_synced.exists()  # the not-yet-done input still gets synced
    assert _first_start_seconds(b_synced) == pytest.approx(15.0)
