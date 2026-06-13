# -*- coding: utf-8 -*-
import json
import types

import numpy as np
import pytest

from ffsubsync import ffsubsync
from ffsubsync.constants import (
    DEFAULT_MAX_FRAMERATE_DEVIATION,
    DEFAULT_MIN_SCORE,
    DEFAULT_QUALITY_MAX_OFFSET_SECONDS,
    SAMPLE_RATE,
)
from ffsubsync.ffsubsync import assess_alignment_quality, build_quality_report
from ffsubsync.subtitle_parser import GenericSubtitleParser

SRT = """1
00:00:10,000 --> 00:00:11,000
Hello

2
00:00:20,000 --> 00:00:21,000
World
"""

_THRESHOLDS = dict(
    min_score=DEFAULT_MIN_SCORE,
    max_offset_seconds=DEFAULT_QUALITY_MAX_OFFSET_SECONDS,
    max_framerate_deviation=DEFAULT_MAX_FRAMERATE_DEVIATION,
)


# ---- pure assessment logic -----------------------------------------------

def test_quality_ok_for_plausible_alignment():
    assert assess_alignment_quality(500.0, 3.0, 1.0, **_THRESHOLDS) == []


def test_quality_rejects_negative_score():
    reasons = assess_alignment_quality(-1.0, 3.0, 1.0, **_THRESHOLDS)
    assert len(reasons) == 1 and "score" in reasons[0]


def test_quality_rejects_large_offset():
    reasons = assess_alignment_quality(500.0, 45.0, 1.0, **_THRESHOLDS)
    assert len(reasons) == 1 and "offset" in reasons[0]


def test_default_framerate_threshold_allows_all_real_corrections():
    # the biggest correction ffsubsync makes is 25/23.976 ~= 1.0427, and a typical
    # --gss result stays well within +/-0.1; none should trip the default threshold
    for scale in (25.0 / 24.0, 25.0 / 23.976, 24.0 / 25.0, 1.05, 0.95):
        assert assess_alignment_quality(500.0, 3.0, scale, **_THRESHOLDS) == []


def test_tightened_framerate_threshold_rejects_correction():
    reasons = assess_alignment_quality(
        500.0,
        3.0,
        25.0 / 24.0,
        min_score=0.0,
        max_offset_seconds=30.0,
        max_framerate_deviation=0.01,
    )
    assert len(reasons) == 1 and "framerate" in reasons[0]


def test_quality_reports_multiple_reasons():
    reasons = assess_alignment_quality(
        -5.0, 99.0, 1.5, min_score=0.0, max_offset_seconds=30.0, max_framerate_deviation=0.1
    )
    assert len(reasons) == 3


# ---- end-to-end behavior in try_sync -------------------------------------

def _fake_aligner(score, offset_samples):
    class _Fake:
        def __init__(self, *a, **k):
            pass

        def fit_transform(self, refstring, subpipes):
            return (score, offset_samples), subpipes[0]

    return _Fake


def _run_try_sync(tmp_path, monkeypatch, *, score, offset_seconds, **arg_overrides):
    srtin = tmp_path / "in.srt"
    srtin.write_text(SRT)
    srtout = tmp_path / "out.srt"
    args = ffsubsync.make_parser().parse_args(
        ["ref.mkv", "-i", str(srtin), "-o", str(srtout)]
    )
    args.skip_infer_framerate_ratio = True
    for k, v in arg_overrides.items():
        setattr(args, k, v)
    monkeypatch.setattr(
        ffsubsync,
        "MaxScoreAligner",
        _fake_aligner(score, int(offset_seconds * SAMPLE_RATE)),
    )
    reference_pipe = types.SimpleNamespace(transform=lambda _: np.zeros(10))
    result = {"retval": 0}
    ok = ffsubsync.try_sync(args, reference_pipe, result)
    return ok, srtout


def _first_start_seconds(path):
    parser = GenericSubtitleParser()
    parser.fit(str(path))
    return list(parser.subs_)[0].start.total_seconds()


def test_try_sync_skips_and_writes_original_on_low_quality(tmp_path, monkeypatch):
    # offset of 300s blows past the 30s quality threshold -> leave subs unmodified
    ok, srtout = _run_try_sync(
        tmp_path, monkeypatch, score=500.0, offset_seconds=300.0,
        skip_sync_on_low_quality=True, max_offset_seconds=600,
    )
    assert ok is False
    assert _first_start_seconds(srtout) == pytest.approx(10.0)  # unchanged


def test_try_sync_applies_when_quality_is_acceptable(tmp_path, monkeypatch):
    ok, srtout = _run_try_sync(
        tmp_path, monkeypatch, score=500.0, offset_seconds=5.0,
        skip_sync_on_low_quality=True,
    )
    assert ok is True
    assert _first_start_seconds(srtout) == pytest.approx(15.0)  # shifted +5s


def test_try_sync_ignores_quality_without_flag(tmp_path, monkeypatch):
    # same bad offset, but the flag is off, so it is applied anyway
    ok, srtout = _run_try_sync(
        tmp_path, monkeypatch, score=500.0, offset_seconds=300.0,
        skip_sync_on_low_quality=False, max_offset_seconds=600,
    )
    assert ok is True
    assert _first_start_seconds(srtout) == pytest.approx(310.0)


def test_cli_parses_quality_flags():
    args = ffsubsync.make_parser().parse_args(
        [
            "movie.mkv",
            "--skip-sync-on-low-quality",
            "--min-score", "100",
            "--quality-max-offset-seconds", "20",
            "--max-framerate-deviation", "0.03",
        ]
    )
    assert args.skip_sync_on_low_quality is True
    assert args.min_score == 100.0
    assert args.quality_max_offset_seconds == 20.0
    assert args.max_framerate_deviation == 0.03


# ---- structured report builder (build_quality_report) ---------------------

def test_build_quality_report_records_values_thresholds_and_checks():
    report = build_quality_report(
        -1.0,
        45.0,
        25.0 / 24.0,
        min_score=0.0,
        max_offset_seconds=30.0,
        max_framerate_deviation=0.01,
    )
    assert report["low_quality"] is True
    assert len(report["reasons"]) == 3
    assert report["metrics"]["score"] == pytest.approx(-1.0)
    assert report["metrics"]["offset_seconds"] == pytest.approx(45.0)
    assert report["metrics"]["framerate_scale_factor"] == pytest.approx(25.0 / 24.0)
    assert report["metrics"]["framerate_deviation"] == pytest.approx(
        abs(25.0 / 24.0 - 1.0)
    )
    assert report["thresholds"] == {
        "min_score": 0.0,
        "max_offset_seconds": 30.0,
        "max_framerate_deviation": 0.01,
    }
    assert report["checks"]["score"]["passed"] is False
    assert report["checks"]["offset_seconds"]["passed"] is False
    assert report["checks"]["framerate_deviation"]["passed"] is False
    assert report["checks"]["offset_seconds"]["value"] == pytest.approx(45.0)
    assert report["checks"]["offset_seconds"]["threshold"] == 30.0


def test_build_quality_report_clean_alignment_has_no_reasons():
    report = build_quality_report(500.0, 3.0, 1.0, **_THRESHOLDS)
    assert report["low_quality"] is False
    assert report["reasons"] == []
    json.dumps(report)  # must be JSON-serializable


def test_build_quality_report_is_json_safe_with_numpy_inputs():
    # the real aligner returns numpy scalars; the report must still serialize and
    # expose native python types (numpy bool_/float64 are not JSON-serializable)
    report = build_quality_report(
        np.float64(-1.0),
        np.float64(45.0),
        np.float64(1.5),
        min_score=0.0,
        max_offset_seconds=30.0,
        max_framerate_deviation=0.1,
    )
    json.dumps(report)
    assert isinstance(report["metrics"]["score"], float)
    assert isinstance(report["checks"]["score"]["passed"], bool)


# ---- sidecar JSON written by try_sync ------------------------------------

def _report_path_for(subtitle_path):
    return subtitle_path.parent / (subtitle_path.name + ".quality.json")


def test_try_sync_writes_structured_report_sidecar_single_input(tmp_path, monkeypatch):
    ok, srtout = _run_try_sync(
        tmp_path, monkeypatch, score=500.0, offset_seconds=300.0,
        skip_sync_on_low_quality=True, max_offset_seconds=600,
    )
    assert ok is False
    assert _first_start_seconds(srtout) == pytest.approx(10.0)  # original, unmodified
    report_path = _report_path_for(srtout)
    assert report_path.exists()
    report = json.loads(report_path.read_text())
    assert report["low_quality"] is True
    assert any("offset" in reason for reason in report["reasons"])
    assert report["metrics"]["offset_seconds"] == pytest.approx(300.0)
    assert report["metrics"]["framerate_scale_factor"] == pytest.approx(1.0)
    assert (
        report["thresholds"]["max_offset_seconds"]
        == DEFAULT_QUALITY_MAX_OFFSET_SECONDS
    )
    assert report["thresholds"]["min_score"] == DEFAULT_MIN_SCORE
    assert report["checks"]["offset_seconds"]["passed"] is False
    assert report["checks"]["offset_seconds"]["value"] == pytest.approx(300.0)
    assert (
        report["checks"]["offset_seconds"]["threshold"]
        == DEFAULT_QUALITY_MAX_OFFSET_SECONDS
    )
    assert report["checks"]["score"]["passed"] is True
    assert report["checks"]["framerate_deviation"]["passed"] is True


def test_try_sync_writes_no_report_when_quality_acceptable(tmp_path, monkeypatch):
    ok, srtout = _run_try_sync(
        tmp_path, monkeypatch, score=500.0, offset_seconds=5.0,
        skip_sync_on_low_quality=True,
    )
    assert ok is True
    assert not _report_path_for(srtout).exists()


def _run_try_sync_multi(
    tmp_path, monkeypatch, srtins, *, score, offset_seconds, **arg_overrides
):
    args = ffsubsync.make_parser().parse_args(
        ["ref.mkv", "-i", *[str(p) for p in srtins], "--overwrite-input"]
    )
    args.skip_infer_framerate_ratio = True
    for k, v in arg_overrides.items():
        setattr(args, k, v)
    monkeypatch.setattr(
        ffsubsync,
        "MaxScoreAligner",
        _fake_aligner(score, int(offset_seconds * SAMPLE_RATE)),
    )
    reference_pipe = types.SimpleNamespace(transform=lambda _: np.zeros(10))
    result = {"retval": 0}
    return ffsubsync.try_sync(args, reference_pipe, result)


def test_try_sync_writes_one_report_per_input_for_multiple_inputs(
    tmp_path, monkeypatch
):
    srtins = []
    for name in ("a.srt", "b.srt"):
        path = tmp_path / name
        path.write_text(SRT)
        srtins.append(path)
    ok = _run_try_sync_multi(
        tmp_path, monkeypatch, srtins, score=500.0, offset_seconds=300.0,
        skip_sync_on_low_quality=True, max_offset_seconds=600,
    )
    assert ok is False
    for path in srtins:
        # --overwrite-input rewrites each input with its own original subtitles
        assert _first_start_seconds(path) == pytest.approx(10.0)
        report_path = _report_path_for(path)
        assert report_path.exists()
        report = json.loads(report_path.read_text())
        assert report["low_quality"] is True
        assert any("offset" in reason for reason in report["reasons"])
        assert report["metrics"]["offset_seconds"] == pytest.approx(300.0)
        assert (
            report["thresholds"]["max_offset_seconds"]
            == DEFAULT_QUALITY_MAX_OFFSET_SECONDS
        )
        assert report["checks"]["offset_seconds"]["passed"] is False
        assert report["checks"]["score"]["passed"] is True
