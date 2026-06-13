# -*- coding: utf-8 -*-

"""
Small-array tests for the input diagnostic (analyze) capability.

These cover:
  * the pure judgment helpers that form the single source of truth, and
  * checker.analyze / matchering.analyze built on top of them,
proving the diagnostic verdicts never diverge from what check()/process() do.
"""

import json

import numpy as np
import pytest
import soundfile as sf

import matchering as mg
from matchering import Config
from matchering.log import ModuleError
from matchering.checker import (
    analyze,
    check,
    length_limits,
    classify_length,
    classify_channels,
    needs_resampling,
    classify_clipping_limiting,
)


@pytest.fixture(autouse=True)
def _reset_log():
    # Some tests install a capturing log handler; make sure it never leaks.
    yield
    mg.log()


# --------------------------------------------------------------------------- #
# Small-array builders
# --------------------------------------------------------------------------- #


def stereo(values_1d: np.ndarray) -> np.ndarray:
    """Turn a 1D signal into a 2-channel (frames, 2) array."""
    column = np.asarray(values_1d, dtype=np.float64).reshape(-1, 1)
    return np.repeat(column, repeats=2, axis=1)


def clean_stereo(length: int = 5000) -> np.ndarray:
    # A ramp whose peak (+/-0.5) occurs only at the endpoints, so it is neither
    # clipping nor limiting.
    return stereo(np.linspace(-0.5, 0.5, length))


def clipping_stereo(length: int = 5000, peak_samples: int = 20) -> np.ndarray:
    array = stereo(np.linspace(-0.3, 0.3, length))
    array[:peak_samples] = 1.0  # full-scale samples in both channels
    return array


def limiting_stereo(length: int = 5000, peak_samples: int = 200) -> np.ndarray:
    array = stereo(np.full(length, 0.1))
    array[:peak_samples] = 0.5  # a plateau below full scale, repeated a lot
    return array


# --------------------------------------------------------------------------- #
# Pure judgment helpers (the shared criteria)
# --------------------------------------------------------------------------- #


def test_length_limits_default_config():
    assert length_limits(44100, Config()) == (4096, 900 * 44100)


def test_length_limits_scale_with_sample_rate():
    min_44100, _ = length_limits(44100, Config())
    min_88200, _ = length_limits(88200, Config())
    assert min_88200 == 2 * min_44100


@pytest.mark.parametrize(
    "length, expected",
    [
        (4095, "too_short"),
        (4096, "ok"),  # min is inclusive
        (5000, "ok"),
        (900 * 44100, "ok"),  # max is inclusive
        (900 * 44100 + 1, "too_long"),
    ],
)
def test_classify_length_branches(length, expected):
    min_length, max_length = length_limits(44100, Config())
    assert classify_length(length, min_length, max_length) == expected


@pytest.mark.parametrize(
    "channels, expected",
    [(1, "mono"), (2, "stereo"), (3, "invalid"), (5, "invalid")],
)
def test_classify_channels_branches(channels, expected):
    array = np.zeros((100, channels), dtype=np.float64)
    assert classify_channels(array) == expected


def test_needs_resampling():
    assert needs_resampling(44100, Config()) is False
    assert needs_resampling(48000, Config()) is True


@pytest.mark.parametrize(
    "max_value, max_count, clipping, limiting",
    [
        (1.0, 8, False, False),  # at threshold, not strictly greater
        (1.0, 9, True, False),  # full scale + enough samples -> clipping
        (0.5, 9, False, False),  # not full scale, below limiting threshold
        (0.5, 128, False, False),  # at limiting threshold, not strictly greater
        (0.5, 200, False, True),  # plateau below full scale -> limiting
        (1.0, 5000, True, False),  # full scale always reads as clipping first
    ],
)
def test_classify_clipping_limiting_branches(max_value, max_count, clipping, limiting):
    assert classify_clipping_limiting(max_value, max_count, Config()) == (
        clipping,
        limiting,
    )


# --------------------------------------------------------------------------- #
# analyze() on small arrays
# --------------------------------------------------------------------------- #


def test_analyze_stereo_clean_reports_expected_metrics():
    array = clean_stereo(5000)
    result = analyze(array, 44100, Config(), "target")

    assert result["name"] == "target"
    assert result["sample_rate"] == 44100
    assert result["channels"] == 2
    assert result["length_samples"] == 5000
    assert result["length_seconds"] == pytest.approx(5000 / 44100)
    assert result["channels_status"] == "stereo"
    assert result["sample_rate_status"] == "ok"
    assert result["length_status"] == "ok"
    assert result["length_limits"] == {"min_samples": 4096, "max_samples": 900 * 44100}
    assert result["peak_value"] == pytest.approx(0.5)
    assert result["clipping"] is False
    assert result["limiting"] is False
    assert result["valid"] is True


def test_analyze_mono_input():
    array = np.linspace(-0.4, 0.4, 5000).reshape(-1, 1)
    result = analyze(array, 44100, Config(), "reference")
    assert result["channels"] == 1
    assert result["channels_status"] == "mono"
    # mono is acceptable to check() (it converts to stereo), so it is valid here.
    assert result["valid"] is True


def test_analyze_invalid_channel_count():
    array = np.zeros((5000, 3), dtype=np.float64)
    result = analyze(array, 44100, Config(), "target")
    assert result["channels"] == 3
    assert result["channels_status"] == "invalid"
    assert result["valid"] is False


def test_analyze_flags_resampling_without_mutating():
    array = clean_stereo(5000)
    result = analyze(array, 48000, Config(), "target")
    assert result["sample_rate"] == 48000
    assert result["sample_rate_status"] == "needs_resampling"
    # The diagnostic must not resample: original length is reported as-is.
    assert result["length_samples"] == 5000


def test_analyze_too_short():
    array = clean_stereo(1000)  # below the 4096 minimum
    result = analyze(array, 44100, Config(), "target")
    assert result["length_status"] == "too_short"
    assert result["valid"] is False


def test_analyze_detects_clipping():
    result = analyze(clipping_stereo(), 44100, Config(), "target")
    assert result["peak_value"] == pytest.approx(1.0)
    assert result["peak_sample_count"] == 40  # 20 frames x 2 channels
    assert result["clipping"] is True
    assert result["limiting"] is False


def test_analyze_detects_limiting():
    result = analyze(limiting_stereo(), 44100, Config(), "target")
    assert result["peak_value"] == pytest.approx(0.5)
    assert result["clipping"] is False
    assert result["limiting"] is True


def test_analyze_output_is_json_serializable():
    result = analyze(clipping_stereo(), 44100, Config(), "target")
    restored = json.loads(json.dumps(result))
    assert restored == result
    # No numpy scalar types should leak into the dict.
    for key in ("peak_value", "length_seconds"):
        assert type(result[key]) is float
    for key in ("sample_rate", "channels", "length_samples", "peak_sample_count"):
        assert type(result[key]) is int
    for key in ("clipping", "limiting", "valid"):
        assert type(result[key]) is bool


# --------------------------------------------------------------------------- #
# Consistency: analyze must agree with check()/process() (no forked criteria)
# --------------------------------------------------------------------------- #


def test_valid_input_is_accepted_by_both():
    array = clean_stereo(5000)
    assert analyze(array.copy(), 44100, Config(), "target")["valid"] is True
    # check() must not raise on something analyze() calls valid.
    out, sr = check(array.copy(), 44100, Config(), "target")
    assert sr == 44100
    assert out.shape[1] == 2


def test_invalid_channels_rejected_by_both():
    array = np.zeros((5000, 3), dtype=np.float64)
    assert analyze(array.copy(), 44100, Config(), "target")["valid"] is False
    with pytest.raises(ModuleError):
        check(array.copy(), 44100, Config(), "target")


def test_too_short_rejected_by_both():
    array = clean_stereo(1000)
    assert analyze(array.copy(), 44100, Config(), "target")["valid"] is False
    with pytest.raises(ModuleError):
        check(array.copy(), 44100, Config(), "target")


def test_clipping_verdict_matches_check_warning():
    captured = []
    mg.log(lambda message: captured.append(str(message)))

    array = clipping_stereo()
    result = analyze(array.copy(), 44100, Config(), "target")
    # Drives the same clipping branch inside the real check() path.
    check(array.copy(), 44100, Config(), "target")

    assert result["clipping"] is True
    assert any("clipping" in message.lower() for message in captured)


# --------------------------------------------------------------------------- #
# File-based matchering.analyze wrapper (tiny round trip through the loader)
# --------------------------------------------------------------------------- #


def test_core_analyze_file_roundtrip(tmp_path):
    target_path = tmp_path / "target.wav"
    reference_path = tmp_path / "reference.wav"
    sf.write(target_path, clean_stereo(5000), 44100, subtype="FLOAT")
    sf.write(reference_path, clean_stereo(6000), 44100, subtype="FLOAT")

    result = mg.analyze(str(target_path), str(reference_path))

    assert set(result) == {"target", "reference"}
    assert result["target"]["length_samples"] == 5000
    assert result["reference"]["length_samples"] == 6000
    for side in result.values():
        assert side["sample_rate"] == 44100
        assert side["channels"] == 2
        assert side["channels_status"] == "stereo"
        assert side["valid"] is True
    json.dumps(result)  # the whole payload stays JSON-serializable
