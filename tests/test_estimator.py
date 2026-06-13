# -*- coding: utf-8 -*-

"""
Pure-function tests for matchering.estimator.estimate_resources.

These tests avoid any audio I/O. Where they verify that the estimator's units match
the real pipeline ("口径一致"), they call the actual internal helpers
(matchering.stage_helpers.match_levels.__calculate_piece_sizes and
matchering.dsp.strided_app_2d) on zero-filled arrays of the estimated length.
"""

import numpy as np
import pytest

import matchering as mg
from matchering import Config, estimate_resources, ResourceEstimate
from matchering.estimator import BYTES_PER_SAMPLE, PEAK_BUFFER_FACTOR
from matchering import dsp
from matchering.stage_helpers import match_levels

# The real piece-splitting helper has a name-mangled-looking module attribute;
# fetch it by string to sidestep any identifier mangling inside test scopes.
_calculate_piece_sizes = getattr(match_levels, "__calculate_piece_sizes")


def test_exports_are_public():
    assert mg.estimate_resources is estimate_resources
    assert mg.ResourceEstimate is ResourceEstimate


def test_basic_stereo_song():
    config = Config()
    est = estimate_resources(180.0, 44100, 2, config)

    assert est.duration_seconds == 180.0
    assert est.sample_rate == 44100
    assert est.channels == 2
    assert est.internal_sample_rate == 44100
    assert est.effective_channels == 2
    assert est.channels_supported is True
    assert est.input_samples == 180 * 44100
    assert est.processing_samples == 180 * 44100
    assert est.exceeds_max_length is False
    assert est.below_min_length is False
    assert est.within_limits is True


def test_result_is_frozen_and_deterministic():
    a = estimate_resources(60.0, 48000, 2)
    b = estimate_resources(60.0, 48000, 2)
    assert a == b
    with pytest.raises(Exception):
        a.divisions = 99  # frozen dataclass


def test_mono_is_upmixed_to_stereo():
    est = estimate_resources(60.0, 44100, 1)
    assert est.effective_channels == 2
    assert est.channels_supported is True
    # Byte estimates use the stereo (post-upmix) width.
    assert est.estimated_processing_bytes == est.processing_samples * 2 * BYTES_PER_SAMPLE


def test_unsupported_channel_count():
    est = estimate_resources(60.0, 44100, 3)
    assert est.effective_channels == 3
    assert est.channels_supported is False
    assert est.within_limits is False


def test_resampling_changes_processing_length_not_input_length():
    # Source at 22050 Hz, internal default 44100 Hz -> processing length doubles.
    est = estimate_resources(10.0, 22050, 2)
    assert est.input_samples == 10 * 22050
    assert est.processing_samples == 10 * 44100


# --- length limits mirror matchering.checker.check -------------------------------


def test_exceeds_max_length_matches_checker_boundary():
    config = Config()  # max_length defaults to 900 seconds
    boundary = config.max_length  # seconds

    at_limit = estimate_resources(boundary, 44100, 2, config)
    assert at_limit.exceeds_max_length is False

    over_limit = estimate_resources(boundary + 1, 44100, 2, config)
    assert over_limit.exceeds_max_length is True
    assert over_limit.within_limits is False
    # Same comparison checker performs: length > max_length * sample_rate.
    assert over_limit.input_samples > config.max_length * 44100


def test_below_min_length_matches_checker_boundary():
    config = Config()
    # checker min length = fft_size * sample_rate // internal_sample_rate
    min_samples = config.fft_size * 44100 // config.internal_sample_rate

    too_short = estimate_resources(0.05, 44100, 2, config)
    assert too_short.input_samples < min_samples
    assert too_short.below_min_length is True
    assert too_short.within_limits is False

    long_enough = estimate_resources(0.2, 44100, 2, config)
    assert long_enough.input_samples >= min_samples
    assert long_enough.below_min_length is False


# --- piece layout mirrors __calculate_piece_sizes --------------------------------


@pytest.mark.parametrize("duration", [0.5, 7.0, 15.0, 33.0, 200.0])
@pytest.mark.parametrize("sample_rate", [44100, 48000])
def test_divisions_and_piece_size_match_real_helper(duration, sample_rate):
    config = Config()
    est = estimate_resources(duration, sample_rate, 2, config)

    # Reproduce exactly what analyze_levels feeds __calculate_piece_sizes: a 1-D mid
    # channel of the internal-rate length.
    mid = np.zeros(est.processing_samples, dtype=np.float64)
    _, divisions, piece_size = _calculate_piece_sizes(
        mid, config.max_piece_size, "TARGET", config.internal_sample_rate
    )

    assert est.divisions == divisions
    assert est.piece_size == piece_size


# --- preview layout mirrors strided_app_2d ---------------------------------------


@pytest.mark.parametrize("duration", [10.0, 30.0, 31.0, 120.0, 600.0])
def test_preview_windows_match_strided_app_2d(duration):
    config = Config()
    est = estimate_resources(duration, 44100, 2, config)

    matrix = np.zeros((est.processing_samples, 2), dtype=np.float64)
    pieces = dsp.strided_app_2d(
        matrix, config.preview_size, config.preview_analysis_step
    )

    assert est.preview_windows == pieces.shape[0]
    assert est.preview_samples == min(config.preview_size, est.processing_samples)


def test_preview_falls_back_to_single_window_for_short_audio():
    config = Config()
    # Shorter than preview_size (30 s by default) -> a single window.
    est = estimate_resources(10.0, 44100, 2, config)
    assert est.preview_windows == 1
    assert est.preview_samples == est.processing_samples


# --- memory estimates ------------------------------------------------------------


def test_memory_estimate_formula_and_factor():
    est = estimate_resources(120.0, 44100, 2)
    assert est.estimated_input_bytes == est.input_samples * 2 * BYTES_PER_SAMPLE
    assert est.estimated_processing_bytes == (
        est.processing_samples * 2 * BYTES_PER_SAMPLE
    )
    expected_peak = int(
        round(
            max(est.estimated_input_bytes, est.estimated_processing_bytes)
            * PEAK_BUFFER_FACTOR
        )
    )
    assert est.estimated_peak_bytes == expected_peak


def test_memory_scales_linearly_with_duration():
    short = estimate_resources(60.0, 44100, 2)
    long = estimate_resources(120.0, 44100, 2)
    assert long.estimated_processing_bytes == 2 * short.estimated_processing_bytes
    assert long.estimated_peak_bytes == 2 * short.estimated_peak_bytes


def test_peak_accounts_for_downsampling_input_buffer():
    # Source rate above internal rate -> the pre-resample buffer dominates the peak.
    config = Config()
    est = estimate_resources(60.0, 96000, 2, config)
    assert est.input_samples > est.processing_samples
    assert est.estimated_peak_bytes == int(
        round(est.estimated_input_bytes * PEAK_BUFFER_FACTOR)
    )


# --- input validation ------------------------------------------------------------


@pytest.mark.parametrize("bad", [0, -1.0, -10])
def test_non_positive_duration_raises(bad):
    with pytest.raises(ValueError):
        estimate_resources(bad, 44100, 2)


@pytest.mark.parametrize("bad", [0, -44100, 44100.0, "44100", True])
def test_invalid_sample_rate_raises(bad):
    with pytest.raises(ValueError):
        estimate_resources(60.0, bad, 2)


@pytest.mark.parametrize("bad", [0, -2, 2.0, True])
def test_invalid_channels_raises(bad):
    with pytest.raises(ValueError):
        estimate_resources(60.0, 44100, bad)


def test_bool_duration_rejected():
    with pytest.raises(ValueError):
        estimate_resources(True, 44100, 2)


def test_invalid_config_type_raises():
    with pytest.raises(TypeError):
        estimate_resources(60.0, 44100, 2, config="not a config")


# --- non-default config is honored ----------------------------------------------


def test_custom_internal_sample_rate_and_piece_size():
    config = Config(internal_sample_rate=48000, max_piece_size=10)
    est = estimate_resources(100.0, 44100, 2, config)
    assert est.internal_sample_rate == 48000
    assert est.processing_samples == 100 * 48000

    mid = np.zeros(est.processing_samples, dtype=np.float64)
    _, divisions, piece_size = _calculate_piece_sizes(
        mid, config.max_piece_size, "TARGET", config.internal_sample_rate
    )
    assert est.divisions == divisions
    assert est.piece_size == piece_size
