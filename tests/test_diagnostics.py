# -*- coding: utf-8 -*-

"""Tests for the public diagnose() and diagnose_pair() API."""

import numpy as np
import pytest
from matchering import Config
from matchering.checker import diagnose, diagnose_pair
from matchering.diagnostics import (
    Severity,
    DiagnosticResult,
    PairDiagnosticResult,
)
from matchering.log import Code


class TestDiagnose:
    def test_healthy_stereo(self, stereo_sine_44100, config):
        arr, sr = stereo_sine_44100
        result = diagnose(arr, sr, config, "target")
        assert isinstance(result, DiagnosticResult)
        assert result.length.severity == Severity.OK
        assert result.channels.severity == Severity.OK
        assert result.sample_rate.severity == Severity.OK
        assert result.clipping.severity == Severity.OK
        assert result.would_process is True

    def test_mono_gets_info(self, mono_sine_44100, config):
        arr, sr = mono_sine_44100
        result = diagnose(arr, sr, config, "target")
        assert result.channels.severity == Severity.INFO
        assert result.channels.is_mono is True
        assert result.would_process is True  # INFO is not fatal
        # Array must NOT have been modified
        assert arr.shape[1] == 1

    def test_too_short_reports_error(self, short_stereo, config):
        """diagnose() must NOT raise -- it reports errors as data."""
        arr, sr = short_stereo
        result = diagnose(arr, sr, config, "target")
        assert result.length.severity == Severity.ERROR
        assert result.would_process is False
        assert result.has_errors is True

    def test_too_long(self, config):
        sr = 44100
        arr = np.zeros((sr * 60 * 20, 2))
        result = diagnose(arr, sr, config, "target")
        assert result.length.severity == Severity.ERROR
        assert result.length.code == Code.ERROR_TARGET_LENGTH_IS_EXCEEDED

    def test_three_channels(self, three_channel, config):
        arr, sr = three_channel
        result = diagnose(arr, sr, config, "target")
        assert result.channels.severity == Severity.ERROR
        assert result.channels.channels == 3
        assert result.channels.code == Code.ERROR_TARGET_NUM_OF_CHANNELS_IS_EXCEEDED

    def test_wrong_sample_rate_target(self, config):
        arr = np.zeros((44100, 2))
        result = diagnose(arr, 48000, config, "target")
        assert result.sample_rate.needs_resample is True
        assert result.sample_rate.severity == Severity.WARNING
        assert result.sample_rate.code == Code.WARNING_TARGET_IS_RESAMPLED

    def test_wrong_sample_rate_reference(self, config):
        arr = np.zeros((44100, 2))
        result = diagnose(arr, 48000, config, "reference")
        assert result.sample_rate.needs_resample is True
        assert result.sample_rate.severity == Severity.INFO  # reference uses INFO
        assert result.sample_rate.code == Code.INFO_REFERENCE_IS_RESAMPLED

    def test_clipping_detected(self, clipped_stereo, config):
        arr, sr = clipped_stereo
        result = diagnose(arr, sr, config, "target")
        assert result.clipping.severity == Severity.WARNING
        assert result.clipping.status == "clipping"
        assert result.clipping.code == Code.WARNING_TARGET_IS_CLIPPING

    def test_reference_skips_clipping(self, clipped_stereo, config):
        arr, sr = clipped_stereo
        result = diagnose(arr, sr, config, "reference")
        assert result.clipping.status == "not_target"
        assert result.clipping.max_value is None

    def test_non_destructive(self, mono_sine_44100, config):
        """The array must be completely unchanged after diagnose()."""
        arr, sr = mono_sine_44100
        arr_copy = arr.copy()
        diagnose(arr, sr, config, "target")
        np.testing.assert_array_equal(arr, arr_copy)

    def test_default_config(self, stereo_sine_44100):
        """diagnose() should work with no config argument."""
        arr, sr = stereo_sine_44100
        result = diagnose(arr, sr)
        assert isinstance(result, DiagnosticResult)
        assert result.would_process is True

    def test_code_assignment_target_short(self, config):
        sr = 44100
        arr = np.zeros((10, 2))
        result = diagnose(arr, sr, config, "target")
        assert result.length.code == Code.ERROR_TARGET_LENGTH_IS_TOO_SMALL

    def test_code_assignment_reference_short(self, config):
        sr = 44100
        arr = np.zeros((10, 2))
        result = diagnose(arr, sr, config, "reference")
        assert result.length.code == Code.ERROR_REFERENCE_LENGTH_LENGTH_TOO_SMALL

    def test_code_assignment_reference_long(self, config):
        sr = 44100
        arr = np.zeros((sr * 60 * 20, 2))
        result = diagnose(arr, sr, config, "reference")
        assert result.length.code == Code.ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED

    def test_has_warnings(self, config):
        """A resampled target should show has_warnings=True."""
        arr = np.zeros((44100, 2))
        result = diagnose(arr, 48000, config, "target")
        assert result.has_warnings is True
        assert result.has_errors is False

    def test_limited_signal(self, config):
        """Many samples at a non-1.0 peak -> limiter detected."""
        arr = np.full((44100, 2), 0.8)
        result = diagnose(arr, 44100, config, "target")
        assert result.clipping.status == "limited"
        assert result.clipping.code == Code.WARNING_TARGET_LIMITER_IS_APPLIED


class TestDiagnosePair:
    def test_healthy_pair(self, stereo_sine_44100, config):
        arr, sr = stereo_sine_44100
        # Make reference slightly different
        ref = arr * 0.8
        result = diagnose_pair(arr, sr, ref, sr, config)
        assert isinstance(result, PairDiagnosticResult)
        assert result.would_process is True
        assert result.equality.are_equal is False

    def test_equal_arrays(self, stereo_sine_44100, config):
        arr, sr = stereo_sine_44100
        result = diagnose_pair(arr, sr, arr.copy(), sr, config)
        assert result.equality.severity == Severity.ERROR
        assert result.equality.are_equal is True
        assert result.equality.code == Code.ERROR_TARGET_EQUALS_REFERENCE
        assert result.would_process is False

    def test_allow_equality_skips_check(self, stereo_sine_44100, config):
        arr, sr = stereo_sine_44100
        result = diagnose_pair(arr, sr, arr.copy(), sr, config, allow_equality=True)
        assert result.equality.severity == Severity.OK

    def test_mismatched_sample_rates(self, config):
        """Compound validation catches mismatched sample rates."""
        target = np.zeros((44100 * 2, 2))
        ref = np.zeros((48000 * 2, 2))  # different rate
        result = diagnose_pair(target, 44100, ref, 48000, config)
        assert result.compound.severity == Severity.ERROR
        assert result.compound.sample_rates_match is False

    def test_one_too_short(self, stereo_sine_44100, config):
        arr, sr = stereo_sine_44100
        short = np.zeros((10, 2))
        result = diagnose_pair(arr, sr, short, sr, config)
        assert result.reference.has_errors is True
        assert result.would_process is False

    def test_default_config(self, stereo_sine_44100):
        """diagnose_pair() should work with no config argument."""
        arr, sr = stereo_sine_44100
        ref = arr * 0.9
        result = diagnose_pair(arr, sr, ref, sr)
        assert isinstance(result, PairDiagnosticResult)
        assert result.would_process is True
