# -*- coding: utf-8 -*-

"""Tests for the extracted _analyze_* pure functions."""

import numpy as np
import pytest
from matchering.checker import (
    _analyze_length,
    _analyze_channels,
    _analyze_sample_rate,
    _analyze_clipping_limiting,
    _analyze_equality,
    _analyze_compound,
)
from matchering.diagnostics import Severity


class TestAnalyzeLength:
    def test_ok(self, config):
        sr = 44100
        arr = np.zeros((sr * 10, 2))  # 10 seconds
        max_len = config.max_length * sr
        min_len = config.fft_size * sr // config.internal_sample_rate
        f = _analyze_length(arr, sr, max_len, min_len)
        assert f.severity == Severity.OK
        assert f.length_samples == sr * 10
        assert f.min_samples == min_len
        assert f.max_samples == max_len
        assert abs(f.length_seconds - 10.0) < 0.01

    def test_too_long(self, config):
        sr = 44100
        arr = np.zeros((sr * 60 * 20, 2))  # 20 minutes > 15 min max
        max_len = config.max_length * sr
        min_len = config.fft_size * sr // config.internal_sample_rate
        f = _analyze_length(arr, sr, max_len, min_len)
        assert f.severity == Severity.ERROR
        assert f.length_samples > f.max_samples

    def test_too_short(self, config):
        sr = 44100
        arr = np.zeros((10, 2))  # 10 samples, way below min
        max_len = config.max_length * sr
        min_len = config.fft_size * sr // config.internal_sample_rate
        f = _analyze_length(arr, sr, max_len, min_len)
        assert f.severity == Severity.ERROR
        assert f.length_samples < f.min_samples


class TestAnalyzeChannels:
    def test_stereo(self):
        f = _analyze_channels(np.zeros((100, 2)))
        assert f.severity == Severity.OK
        assert f.channels == 2
        assert not f.is_mono

    def test_mono(self):
        f = _analyze_channels(np.zeros((100, 1)))
        assert f.severity == Severity.INFO
        assert f.channels == 1
        assert f.is_mono

    def test_three_channels(self):
        f = _analyze_channels(np.zeros((100, 3)))
        assert f.severity == Severity.ERROR
        assert f.channels == 3


class TestAnalyzeSampleRate:
    def test_matching(self):
        f = _analyze_sample_rate(44100, 44100)
        assert f.severity == Severity.OK
        assert not f.needs_resample

    def test_needs_resample(self):
        f = _analyze_sample_rate(48000, 44100)
        assert f.needs_resample
        assert f.sample_rate == 48000
        assert f.internal_sample_rate == 44100


class TestAnalyzeClippingLimiting:
    def test_clean(self):
        np.random.seed(42)
        arr = 0.5 * np.random.randn(44100, 2)
        f = _analyze_clipping_limiting(arr, 8, 128)
        assert f.severity == Severity.OK
        assert f.status == "clean"
        assert f.max_value is not None
        assert f.max_count is not None

    def test_clipping(self, clipped_stereo):
        arr, _ = clipped_stereo
        f = _analyze_clipping_limiting(arr, 8, 128)
        assert f.severity == Severity.WARNING
        assert f.status == "clipping"
        assert np.isclose(f.max_value, 1.0)

    def test_limited(self):
        """Many samples at a non-1.0 peak -> limiter detected."""
        arr = np.full((44100, 2), 0.8)
        f = _analyze_clipping_limiting(arr, 8, 128)
        assert f.severity == Severity.WARNING
        assert f.status == "limited"

    def test_below_threshold(self):
        """Peak count above clipping but below limited threshold -> clean."""
        # 50 samples at peak (above 8, below 128), max_value not close to 1.0
        arr = np.full((44100, 2), 0.5)
        arr[:50, :] = 0.7  # 100 samples total at 0.7 (50 * 2 channels)
        f = _analyze_clipping_limiting(arr, 8, 128)
        # max_count=100 > clipping_threshold=8, max_value=0.7 not close to 1.0
        # max_count=100 < limited_threshold=128 -> still "clean"
        assert f.severity == Severity.OK
        assert f.status == "clean"


class TestAnalyzeEquality:
    def test_different(self):
        a = np.zeros((100, 2))
        b = np.ones((100, 2))
        f = _analyze_equality(a, b)
        assert f.severity == Severity.OK
        assert not f.are_equal

    def test_equal(self):
        a = np.ones((100, 2))
        f = _analyze_equality(a, a.copy())
        assert f.severity == Severity.ERROR
        assert f.are_equal

    def test_different_shapes(self):
        a = np.zeros((100, 2))
        b = np.zeros((200, 2))
        f = _analyze_equality(a, b)
        assert f.severity == Severity.OK


class TestAnalyzeCompound:
    def test_all_ok(self):
        t = np.zeros((5000, 2))
        r = np.zeros((5000, 2))
        f = _analyze_compound(t, 44100, r, 44100, 44100, 4096)
        assert f.severity == Severity.OK
        assert f.sample_rates_match
        assert f.channels_match
        assert f.lengths_sufficient

    def test_sr_mismatch(self):
        t = np.zeros((5000, 2))
        r = np.zeros((5000, 2))
        f = _analyze_compound(t, 44100, r, 48000, 44100, 4096)
        assert f.severity == Severity.ERROR
        assert not f.sample_rates_match

    def test_channels_mismatch(self):
        t = np.zeros((5000, 2))
        r = np.zeros((5000, 1))
        f = _analyze_compound(t, 44100, r, 44100, 44100, 4096)
        assert f.severity == Severity.ERROR
        assert not f.channels_match

    def test_too_short(self):
        t = np.zeros((5000, 2))
        r = np.zeros((100, 2))
        f = _analyze_compound(t, 44100, r, 44100, 44100, 4096)
        assert f.severity == Severity.ERROR
        assert not f.lengths_sufficient
