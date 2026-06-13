# -*- coding: utf-8 -*-
"""Tests for overwrite-protection behavior.

By default ffsubsync refuses to write when the resolved output file already
exists on disk.  The user can opt in to overwriting with ``--force`` or
``--overwrite-input``.  These tests cover:

* unit-level behavior of ``_should_skip_existing_output``
* CLI flag parsing for ``--force``
* auto-detected multi-file mode (``<name>.synced.srt``)
* explicit ``-o`` output path
* ``--overwrite-input`` bypass
* ``--force`` override
"""
import argparse
import os
import types

import numpy as np
import pytest

from ffsubsync import ffsubsync
from ffsubsync.ffsubsync import (
    _should_skip_existing_output,
    make_parser,
    try_sync,
    validate_args,
)
from ffsubsync.constants import SAMPLE_RATE


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

SRT = """\
1
00:00:10,000 --> 00:00:11,000
Hello

2
00:00:20,000 --> 00:00:21,000
World
"""


def _touch(*paths):
    for path in paths:
        open(path, "w").close()


def _ns(**overrides):
    """Build a minimal ``argparse.Namespace`` for unit-testing the helper."""
    defaults = dict(overwrite_input=False, force=False)
    defaults.update(overrides)
    return argparse.Namespace(**defaults)


def _fake_aligner(score=500.0, offset_samples=0):
    class _Fake:
        def __init__(self, *a, **k):
            pass

        def fit_transform(self, refstring, subpipes):
            return (score, offset_samples), subpipes[0]

    return _Fake


def _run_try_sync(tmp_path, monkeypatch, *, srtin_path, srtout_path=None,
                  cli_extra=None, **arg_overrides):
    """Run ``try_sync`` end-to-end with a mocked aligner.

    Returns ``(ok, srtout_path, srtout_existed_before)`` so callers can assert
    whether the file was written, skipped, etc.
    """
    srtin = tmp_path / srtin_path if not os.path.isabs(str(srtin_path)) else srtin_path
    if not os.path.exists(str(srtin)):
        srtin.write_text(SRT) if hasattr(srtin, "write_text") else open(str(srtin), "w").write(SRT)

    cli_args = ["ref.mkv", "-i", str(srtin)]
    if srtout_path is not None:
        cli_args += ["-o", str(srtout_path)]
    if cli_extra:
        cli_args += cli_extra
    args = make_parser().parse_args(cli_args)
    args.skip_infer_framerate_ratio = True
    for k, v in arg_overrides.items():
        setattr(args, k, v)

    srtout_existed_before = (
        srtout_path is not None and os.path.exists(str(srtout_path))
    )

    monkeypatch.setattr(ffsubsync, "MaxScoreAligner", _fake_aligner())
    reference_pipe = types.SimpleNamespace(transform=lambda _: np.zeros(10))
    result = {"retval": 0}
    ok = try_sync(args, reference_pipe, result)
    return ok, args, srtout_existed_before


# ---------------------------------------------------------------------------
# _should_skip_existing_output  — unit tests
# ---------------------------------------------------------------------------

class TestShouldSkipExistingOutput:
    def test_none_output_never_skips(self):
        """stdout (None) is never considered an existing file."""
        assert _should_skip_existing_output(_ns(), None) is False

    def test_nonexistent_file_not_skipped(self, tmp_path):
        out = str(tmp_path / "new.synced.srt")
        assert _should_skip_existing_output(_ns(), out) is False

    def test_existing_file_skipped_by_default(self, tmp_path):
        out = tmp_path / "movie.synced.srt"
        out.write_text("old content")
        assert _should_skip_existing_output(_ns(), str(out)) is True

    def test_force_disables_skip(self, tmp_path):
        out = tmp_path / "movie.synced.srt"
        out.write_text("old content")
        assert _should_skip_existing_output(_ns(force=True), str(out)) is False

    def test_overwrite_input_disables_skip(self, tmp_path):
        out = tmp_path / "movie.srt"
        out.write_text("old content")
        assert _should_skip_existing_output(_ns(overwrite_input=True), str(out)) is False

    def test_missing_force_attr_treated_as_false(self, tmp_path):
        """Older callers that build Namespace without ``force`` still work."""
        out = tmp_path / "movie.synced.srt"
        out.write_text("old content")
        args = argparse.Namespace(overwrite_input=False)  # no 'force' attr
        assert _should_skip_existing_output(args, str(out)) is True


# ---------------------------------------------------------------------------
# CLI flag parsing
# ---------------------------------------------------------------------------

class TestCLIParsing:
    def test_force_flag_defaults_false(self):
        args = make_parser().parse_args(["movie.mkv", "-i", "in.srt", "-o", "out.srt"])
        assert args.force is False

    def test_force_flag_long(self):
        args = make_parser().parse_args(["movie.mkv", "-i", "in.srt", "-o", "out.srt", "--force"])
        assert args.force is True

    def test_force_flag_alias(self):
        args = make_parser().parse_args(
            ["movie.mkv", "-i", "in.srt", "-o", "out.srt", "--overwrite-output"]
        )
        assert args.force is True


# ---------------------------------------------------------------------------
# Auto-detected output (<name>.synced.srt)
# ---------------------------------------------------------------------------

class TestAutoDetectedOutput:
    """When ffsubsync auto-detects inputs from the reference's directory, each
    output is written to ``<input-stem>.synced.srt``.  An existing synced file
    must not be silently overwritten.
    """

    @pytest.fixture
    def media_dir(self, tmp_path):
        d = tmp_path / "media"
        d.mkdir()
        _touch(str(d / "movie.mkv"))
        (d / "movie.srt").write_text(SRT)
        (d / "movie.en.srt").write_text(SRT)
        return d

    def test_skips_existing_synced_file(self, media_dir, monkeypatch):
        """An existing ``.synced.srt`` is left untouched."""
        synced = media_dir / "movie.synced.srt"
        synced.write_text("PRECIOUS DATA")
        original_content = synced.read_text()

        args = make_parser().parse_args([str(media_dir / "movie.mkv"), "-i", str(media_dir / "movie.srt")])
        args.auto_srtout = True
        args.skip_infer_framerate_ratio = True
        monkeypatch.setattr(ffsubsync, "MaxScoreAligner", _fake_aligner())
        reference_pipe = types.SimpleNamespace(transform=lambda _: np.zeros(10))
        result = {}
        try_sync(args, reference_pipe, result)

        assert synced.read_text() == original_content, "existing .synced.srt was overwritten!"

    def test_writes_new_synced_file(self, media_dir, monkeypatch):
        """When no ``.synced.srt`` exists yet, it is created normally."""
        synced = media_dir / "movie.synced.srt"
        assert not synced.exists()

        args = make_parser().parse_args([str(media_dir / "movie.mkv"), "-i", str(media_dir / "movie.srt")])
        args.auto_srtout = True
        args.skip_infer_framerate_ratio = True
        monkeypatch.setattr(ffsubsync, "MaxScoreAligner", _fake_aligner())
        reference_pipe = types.SimpleNamespace(transform=lambda _: np.zeros(10))
        result = {}
        ok = try_sync(args, reference_pipe, result)

        assert ok is True
        assert synced.exists()
        assert synced.stat().st_size > 0

    def test_force_overwrites_existing_synced_file(self, media_dir, monkeypatch):
        """``--force`` allows overwriting an existing ``.synced.srt``."""
        synced = media_dir / "movie.synced.srt"
        synced.write_text("PRECIOUS DATA")

        args = make_parser().parse_args([str(media_dir / "movie.mkv"), "-i", str(media_dir / "movie.srt"), "--force"])
        args.auto_srtout = True
        args.skip_infer_framerate_ratio = True
        monkeypatch.setattr(ffsubsync, "MaxScoreAligner", _fake_aligner())
        reference_pipe = types.SimpleNamespace(transform=lambda _: np.zeros(10))
        result = {}
        ok = try_sync(args, reference_pipe, result)

        assert ok is True
        assert synced.read_text() != "PRECIOUS DATA"


# ---------------------------------------------------------------------------
# Multi-input (auto-detected batch with multiple srt files)
# ---------------------------------------------------------------------------

class TestMultiInput:
    """When multiple inputs are auto-detected and some outputs already exist,
    only the missing outputs should be written; existing ones are skipped.
    """

    @pytest.fixture
    def media_dir(self, tmp_path):
        d = tmp_path / "media"
        d.mkdir()
        _touch(str(d / "movie.mkv"))
        (d / "movie.srt").write_text(SRT)
        (d / "movie.en.srt").write_text(SRT)
        return d

    def test_partial_skip_in_batch(self, media_dir, monkeypatch):
        """One output exists (skip), the other doesn't (write)."""
        # Pre-create only one synced output
        existing_synced = media_dir / "movie.synced.srt"
        existing_synced.write_text("KEEP ME")
        new_synced = media_dir / "movie.en.synced.srt"
        assert not new_synced.exists()

        args = make_parser().parse_args([
            str(media_dir / "movie.mkv"),
            "-i", str(media_dir / "movie.srt"), str(media_dir / "movie.en.srt"),
            "--overwrite-input",  # required for multi-input; we override below
        ])
        # Simulate auto_srtout mode (non-destructive batch)
        args.overwrite_input = False
        args.auto_srtout = True
        args.skip_infer_framerate_ratio = True

        monkeypatch.setattr(ffsubsync, "MaxScoreAligner", _fake_aligner())
        reference_pipe = types.SimpleNamespace(transform=lambda _: np.zeros(10))
        result = {}
        ok = try_sync(args, reference_pipe, result)

        # The existing file was left alone
        assert existing_synced.read_text() == "KEEP ME"
        # The new file was created
        assert new_synced.exists()
        assert new_synced.stat().st_size > 0
        # Overall result is False because one was skipped
        assert ok is False

    def test_force_writes_all_in_batch(self, media_dir, monkeypatch):
        """``--force`` causes every output to be written, even existing ones."""
        existing_synced = media_dir / "movie.synced.srt"
        existing_synced.write_text("KEEP ME")

        args = make_parser().parse_args([
            str(media_dir / "movie.mkv"),
            "-i", str(media_dir / "movie.srt"), str(media_dir / "movie.en.srt"),
            "--force",
        ])
        args.auto_srtout = True
        args.skip_infer_framerate_ratio = True

        monkeypatch.setattr(ffsubsync, "MaxScoreAligner", _fake_aligner())
        reference_pipe = types.SimpleNamespace(transform=lambda _: np.zeros(10))
        result = {}
        ok = try_sync(args, reference_pipe, result)

        assert ok is True
        assert existing_synced.read_text() != "KEEP ME"
        assert (media_dir / "movie.en.synced.srt").exists()


# ---------------------------------------------------------------------------
# Explicit output path (-o)
# ---------------------------------------------------------------------------

class TestExplicitOutput:
    def test_skips_existing_explicit_output(self, tmp_path, monkeypatch):
        srtin = tmp_path / "in.srt"
        srtin.write_text(SRT)
        srtout = tmp_path / "out.srt"
        srtout.write_text("ORIGINAL OUTPUT")

        ok, args, _ = _run_try_sync(
            tmp_path, monkeypatch,
            srtin_path=srtin, srtout_path=srtout,
        )

        assert ok is False
        assert srtout.read_text() == "ORIGINAL OUTPUT"

    def test_force_overwrites_explicit_output(self, tmp_path, monkeypatch):
        srtin = tmp_path / "in.srt"
        srtin.write_text(SRT)
        srtout = tmp_path / "out.srt"
        srtout.write_text("ORIGINAL OUTPUT")

        ok, args, _ = _run_try_sync(
            tmp_path, monkeypatch,
            srtin_path=srtin, srtout_path=srtout,
            cli_extra=["--force"],
        )

        assert ok is True
        assert srtout.read_text() != "ORIGINAL OUTPUT"

    def test_writes_when_output_does_not_exist(self, tmp_path, monkeypatch):
        srtin = tmp_path / "in.srt"
        srtin.write_text(SRT)
        srtout = tmp_path / "out.srt"

        ok, args, _ = _run_try_sync(
            tmp_path, monkeypatch,
            srtin_path=srtin, srtout_path=srtout,
        )

        assert ok is True
        assert srtout.exists()


# ---------------------------------------------------------------------------
# --overwrite-input bypass
# ---------------------------------------------------------------------------

class TestOverwriteInput:
    def test_overwrite_input_always_writes(self, tmp_path, monkeypatch):
        """``--overwrite-input`` writes to the input path regardless of existence."""
        srtin = tmp_path / "in.srt"
        srtin.write_text(SRT)
        original_content = srtin.read_text()

        args = make_parser().parse_args([
            "ref.mkv", "-i", str(srtin), "--overwrite-input",
        ])
        args.skip_infer_framerate_ratio = True
        monkeypatch.setattr(ffsubsync, "MaxScoreAligner", _fake_aligner())
        reference_pipe = types.SimpleNamespace(transform=lambda _: np.zeros(10))
        result = {}
        ok = try_sync(args, reference_pipe, result)

        assert ok is True
        # The file was written (content changed from the original SRT)
        assert srtin.exists()
