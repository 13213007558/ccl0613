# -*- coding: utf-8 -*-

"""Lightweight tests for the optional analysis mode of the Hyrax limiter.

Runnable two ways:
    python3 tests/test_limiter_analysis.py
    pytest tests/test_limiter_analysis.py
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from matchering.defaults import Config
from matchering.limiter import limit, LimiterAnalysis


def _config() -> Config:
    return Config()


def _quiet_signal(length: int = 8000) -> np.ndarray:
    # Comfortably below the limiter threshold -> the limiter is not needed.
    return np.full((length, 2), 0.1, dtype=np.float64)


def _loud_region_signal(length: int = 8000):
    # Mostly quiet with one loud block that exceeds the threshold.
    array = np.full((length, 2), 0.1, dtype=np.float64)
    loud_start, loud_end = 3000, 4000
    array[loud_start:loud_end] = 1.5
    return array, loud_start, loud_end


def test_limit_default_returns_plain_array():
    cfg = _config()
    array, _, _ = _loud_region_signal()
    out = limit(array, cfg)
    assert isinstance(out, np.ndarray)
    assert out.shape == array.shape


def test_analyze_does_not_change_output():
    cfg = _config()

    # Triggering input: output must be bit-identical with and without analysis.
    loud, _, _ = _loud_region_signal()
    out_plain = limit(loud, cfg)
    out_analyzed, analysis = limit(loud, cfg, analyze=True)
    assert isinstance(analysis, LimiterAnalysis)
    assert out_analyzed.shape == out_plain.shape
    assert out_analyzed.dtype == out_plain.dtype
    assert np.array_equal(out_plain, out_analyzed)

    # Non-triggering input: same guarantee on the early-return path.
    quiet = _quiet_signal()
    q_plain = limit(quiet, cfg)
    q_analyzed, q_analysis = limit(quiet, cfg, analyze=True)
    assert np.array_equal(q_plain, q_analyzed)
    assert q_analysis.triggered is False


def test_analysis_reports_trigger_reduction_and_ranges():
    cfg = _config()
    loud, loud_start, loud_end = _loud_region_signal()
    _, analysis = limit(loud, cfg, analyze=True)

    # Triggered, with a real, positive gain reduction.
    assert analysis.triggered is True
    assert analysis.max_gain_reduction_db > 0.0
    assert 0.0 < analysis.min_gain < 1.0
    assert analysis.affected_sample_count > 0

    # Ranges are well-formed [start, end), sorted and non-overlapping.
    assert analysis.affected_ranges
    prev_end = -1
    covered = np.zeros(loud.shape[0], dtype=bool)
    for start, end in analysis.affected_ranges:
        assert 0 <= start < end <= loud.shape[0]
        assert start >= prev_end
        prev_end = end
        covered[start:end] = True

    # The limiter must reduce gain at least across the loud block, and the
    # reported sample count must match the covered ranges exactly.
    assert covered[loud_start:loud_end].all()
    assert int(covered.sum()) == analysis.affected_sample_count


def test_not_triggered_analysis_is_empty():
    cfg = _config()
    quiet = _quiet_signal()
    _, analysis = limit(quiet, cfg, analyze=True)
    assert analysis.triggered is False
    assert analysis.max_gain_reduction_db == 0.0
    assert analysis.min_gain == 1.0
    assert analysis.affected_ranges == []
    assert analysis.affected_sample_count == 0


if __name__ == "__main__":
    cases = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for case in cases:
        try:
            case()
            print(f"PASS {case.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {case.__name__}: {exc}")
    print(f"\n{len(cases) - failed}/{len(cases)} passed")
    sys.exit(1 if failed else 0)
