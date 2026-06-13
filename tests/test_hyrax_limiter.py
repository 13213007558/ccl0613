# -*- coding: utf-8 -*-

"""Lightweight tests for the Hyrax limiter and its analysis mode."""

import numpy as np
import pytest

from matchering import Config
from matchering.limiter import limit, LimitReport


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SR = 44100


def _stereo_sine(freq: float, amplitude: float, duration: float) -> np.ndarray:
    """Create a stereo sine wave (samples, 2)."""
    t = np.arange(int(SR * duration)) / SR
    mono = (amplitude * np.sin(2 * np.pi * freq * t)).astype(np.float64)
    return np.column_stack([mono, mono])


def _config(**kw) -> Config:
    return Config(internal_sample_rate=SR, **kw)


# ---------------------------------------------------------------------------
# Backward-compatibility
# ---------------------------------------------------------------------------

class TestBackwardCompatibility:
    """Default limit() must always return a plain ndarray."""

    def test_returns_ndarray_below_threshold(self):
        audio = _stereo_sine(440, 0.5, 0.1)
        result = limit(audio, _config())
        assert isinstance(result, np.ndarray)

    def test_returns_ndarray_above_threshold(self):
        audio = _stereo_sine(1000, 1.5, 0.1)
        result = limit(audio, _config())
        assert isinstance(result, np.ndarray)


# ---------------------------------------------------------------------------
# Analyze mode — return shape
# ---------------------------------------------------------------------------

class TestAnalyzeReturnShape:
    def test_returns_tuple(self):
        audio = _stereo_sine(1000, 1.5, 0.1)
        out = limit(audio, _config(), analyze=True)
        assert isinstance(out, tuple)
        assert len(out) == 2
        audio_out, report = out
        assert isinstance(audio_out, np.ndarray)
        assert isinstance(report, LimitReport)

    def test_returns_tuple_below_threshold(self):
        audio = _stereo_sine(440, 0.5, 0.1)
        audio_out, report = limit(audio, _config(), analyze=True)
        assert isinstance(audio_out, np.ndarray)
        assert isinstance(report, LimitReport)


# ---------------------------------------------------------------------------
# Core guarantee: analyze=True does NOT change the audio output
# ---------------------------------------------------------------------------

class TestAnalyzeDoesNotChangeOutput:
    """The most important contract: the audio bytes must be identical."""

    @pytest.mark.parametrize("amplitude", [0.5, 0.99, 1.0, 1.5, 3.0])
    def test_audio_identical_regardless_of_analyze(self, amplitude):
        audio = _stereo_sine(1000, amplitude, 0.1)
        cfg = _config()

        result_normal = limit(audio.copy(), cfg)
        result_analyze, _ = limit(audio.copy(), cfg, analyze=True)

        np.testing.assert_array_equal(
            result_normal,
            result_analyze,
            err_msg=f"Audio differs at amplitude={amplitude}",
        )

    def test_audio_identical_multitone(self):
        """A more realistic signal: sum of several sines."""
        t = np.arange(int(SR * 0.2)) / SR
        mono = (
            0.8 * np.sin(2 * np.pi * 200 * t)
            + 0.6 * np.sin(2 * np.pi * 800 * t)
            + 0.4 * np.sin(2 * np.pi * 3000 * t)
        )
        audio = np.column_stack([mono, mono])
        cfg = _config()

        result_normal = limit(audio.copy(), cfg)
        result_analyze, _ = limit(audio.copy(), cfg, analyze=True)

        np.testing.assert_array_equal(result_normal, result_analyze)


# ---------------------------------------------------------------------------
# Report — limiter NOT triggered
# ---------------------------------------------------------------------------

class TestReportNotTriggered:
    def test_quiet_signal_not_triggered(self):
        audio = _stereo_sine(440, 0.5, 0.1)
        _, report = limit(audio, _config(), analyze=True)

        assert report.triggered is False
        assert report.max_reduction_db == 0.0
        assert report.max_reduction_linear == 1.0
        assert report.reduction_ranges == []

    def test_audio_unchanged_when_not_triggered(self):
        audio = _stereo_sine(440, 0.5, 0.1)
        audio_out, report = limit(audio.copy(), _config(), analyze=True)
        assert not report.triggered
        np.testing.assert_array_equal(audio_out, audio)


# ---------------------------------------------------------------------------
# Report — limiter triggered
# ---------------------------------------------------------------------------

class TestReportTriggered:
    def test_loud_signal_triggered(self):
        audio = _stereo_sine(1000, 1.5, 0.1)
        _, report = limit(audio, _config(), analyze=True)

        assert report.triggered is True
        assert report.max_reduction_db > 0.0
        assert 0.0 < report.max_reduction_linear < 1.0
        assert len(report.reduction_ranges) > 0

    def test_reduction_ranges_are_valid(self):
        n_samples = int(SR * 0.1)
        audio = _stereo_sine(1000, 1.5, 0.1)
        _, report = limit(audio, _config(), analyze=True)

        for start, end in report.reduction_ranges:
            assert 0 <= start < end <= n_samples

        # Ranges must be sorted and non-overlapping
        for i in range(1, len(report.reduction_ranges)):
            prev_end = report.reduction_ranges[i - 1][1]
            curr_start = report.reduction_ranges[i][0]
            assert prev_end <= curr_start

    def test_more_amplitude_more_reduction(self):
        """Higher amplitude -> more gain reduction (>=)."""
        audio_quiet = _stereo_sine(1000, 1.1, 0.1)
        audio_loud = _stereo_sine(1000, 3.0, 0.1)
        cfg = _config()

        _, report_quiet = limit(audio_quiet, cfg, analyze=True)
        _, report_loud = limit(audio_loud, cfg, analyze=True)

        assert report_loud.max_reduction_db >= report_quiet.max_reduction_db

    def test_analysis_threshold_db_stored(self):
        audio = _stereo_sine(1000, 1.5, 0.1)
        _, report = limit(audio, _config(), analyze=True)
        assert report.analysis_threshold_db == pytest.approx(0.1)


# ---------------------------------------------------------------------------
# _build_report unit tests (white-box)
# ---------------------------------------------------------------------------

class TestBuildReport:
    def test_flat_unity_gain(self):
        from matchering.limiter.hyrax import _build_report

        gain = np.ones(1000)
        report = _build_report(gain, SR)
        assert not report.triggered
        assert report.max_reduction_db == 0.0
        assert report.reduction_ranges == []

    def test_uniform_reduction(self):
        from matchering.limiter.hyrax import _build_report

        gain = np.full(1000, 0.5)  # -6.02 dB everywhere
        report = _build_report(gain, SR)
        assert report.triggered
        assert report.max_reduction_db == pytest.approx(6.02, abs=0.1)
        assert report.max_reduction_linear == pytest.approx(0.5)
        # Single contiguous region covering the whole array
        assert len(report.reduction_ranges) == 1
        assert report.reduction_ranges[0] == (0, 1000)

    def test_two_separate_regions(self):
        from matchering.limiter.hyrax import _build_report

        gain = np.ones(1000)
        gain[100:200] = 0.7  # region 1
        gain[500:600] = 0.7  # region 2
        report = _build_report(gain, SR)

        assert report.triggered
        assert len(report.reduction_ranges) == 2
        assert report.reduction_ranges[0] == (100, 200)
        assert report.reduction_ranges[1] == (500, 600)

    def test_custom_threshold(self):
        from matchering.limiter.hyrax import _build_report

        gain = np.ones(1000)
        gain[100:200] = 0.95  # ~-0.45 dB
        # With default 0.1 dB threshold, 0.95 is below -> region detected
        report_default = _build_report(gain, SR)
        assert len(report_default.reduction_ranges) == 1

        # With 1.0 dB threshold, 0.95 (-0.45 dB) is above -> no region
        report_strict = _build_report(gain, SR, analysis_threshold_db=1.0)
        assert len(report_strict.reduction_ranges) == 0
