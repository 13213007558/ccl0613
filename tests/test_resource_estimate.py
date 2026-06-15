# -*- coding: utf-8 -*-

"""
Tests for matchering.resource_estimate — pure-function resource estimation.

Every test exercises :func:`estimate_resources` without loading any audio
files or touching the filesystem.  The function is deterministic and
side-effect-free, so tests assert on exact arithmetic relationships and
monotonic invariants rather than fuzzy ranges.
"""

import math
import pytest

from matchering import Config, ResourceEstimate, estimate_resources
from matchering.resource_estimate import (
    _BYTES_PER_SAMPLE,
    _PEAK_TRACK_MULTIPLIER,
    _PREVIEW_EXTRA_TRACKS,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def default_config():
    """Vanilla Config with all defaults (44100 Hz, 15-min max, etc.)."""
    return Config()


@pytest.fixture
def short_config():
    """Config capped at 60 seconds — useful for testing max_length capping."""
    return Config(max_length=60, max_piece_size=10)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _track_bytes(num_samples: int) -> int:
    """Bytes for one stereo float64 track of *num_samples* frames."""
    return num_samples * 2 * _BYTES_PER_SAMPLE


# ===================================================================
# 1. Basic correctness — default Config, typical inputs
# ===================================================================

class TestBasicCorrectness:
    """Happy-path tests with default Config and realistic audio params."""

    def test_returns_resource_estimate(self, default_config):
        result = estimate_resources(180, 44100, 2, default_config)
        assert isinstance(result, ResourceEstimate)

    def test_frozen_dataclass(self, default_config):
        result = estimate_resources(180, 44100, 2, default_config)
        with pytest.raises(AttributeError):
            result.peak_memory_bytes = 0  # type: ignore[misc]

    def test_all_fields_positive_for_normal_input(self, default_config):
        est = estimate_resources(300, 44100, 2, default_config)
        assert est.peak_memory_bytes > 0
        assert est.processing_weight > 0
        assert est.num_pieces > 0

    def test_default_3min_stereo_44k(self, default_config):
        """3-minute stereo track at 44.1 kHz — no capping, no resample."""
        est = estimate_resources(180, 44100, 2, default_config)

        num_samples = 180 * 44100  # 7_938_000
        track_bytes = _track_bytes(num_samples)

        assert est.duration_capped is False
        assert est.will_resample is False
        assert est.preview_included is False

        # 2 tracks * PEAK_TRACK_MULTIPLIER (no resample, no preview)
        expected_peak = track_bytes * 2 * _PEAK_TRACK_MULTIPLIER
        assert est.peak_memory_bytes == expected_peak

        # num_pieces mirrors __calculate_piece_sizes
        piece_size = int(default_config.max_piece_size)  # 15 * 44100
        expected_pieces = num_samples // piece_size + 1
        assert est.num_pieces == expected_pieces


# ===================================================================
# 2. Duration capping — consistency with config.max_length
# ===================================================================

class TestDurationCapping:
    """Ensure max_length is honoured exactly as checker.py does."""

    def test_at_max_length_not_capped(self, default_config):
        est = estimate_resources(900, 44100, 2, default_config)
        assert est.duration_capped is False

    def test_beyond_max_length_is_capped(self, default_config):
        est = estimate_resources(901, 44100, 2, default_config)
        assert est.duration_capped is True

    def test_capped_estimate_uses_max_length(self, default_config):
        """A 30-minute file should produce the same estimate as a 15-minute one."""
        est_15 = estimate_resources(900, 44100, 2, default_config)
        est_30 = estimate_resources(1800, 44100, 2, default_config)
        assert est_15.peak_memory_bytes == est_30.peak_memory_bytes
        assert est_15.num_pieces == est_30.num_pieces
        assert est_30.duration_capped is True
        assert est_15.duration_capped is False

    def test_custom_max_length(self, short_config):
        est_ok = estimate_resources(30, 44100, 2, short_config)
        est_over = estimate_resources(120, 44100, 2, short_config)
        assert est_ok.duration_capped is False
        assert est_over.duration_capped is True
        # The capped estimate must equal a 60-second estimate
        est_60 = estimate_resources(60, 44100, 2, short_config)
        assert est_over.peak_memory_bytes == est_60.peak_memory_bytes


# ===================================================================
# 3. max_piece_size consistency — num_pieces
# ===================================================================

class TestNumPieces:
    """num_pieces must match the division formula used in match_levels."""

    def test_piece_count_formula(self, default_config):
        duration = 300  # 5 minutes
        num_samples = int(math.ceil(duration * default_config.internal_sample_rate))
        piece_size = int(default_config.max_piece_size)
        expected = num_samples // piece_size + 1

        est = estimate_resources(duration, 44100, 2, default_config)
        assert est.num_pieces == expected

    def test_shorter_than_one_piece(self, default_config):
        """A 5-second clip is shorter than one 15-second piece → 1 piece."""
        est = estimate_resources(5, 44100, 2, default_config)
        assert est.num_pieces == 1

    def test_exactly_one_piece(self, default_config):
        """Duration == max_piece_size (15 s) → 1 piece (int(1) + 1 = 2? check)."""
        num_samples = 15 * 44100
        piece_size = int(default_config.max_piece_size)
        # 661500 // 661500 + 1 = 2 — matches __calculate_piece_sizes
        expected = num_samples // piece_size + 1
        est = estimate_resources(15, 44100, 2, default_config)
        assert est.num_pieces == expected

    def test_larger_piece_size_fewer_pieces(self):
        cfg_small = Config(max_piece_size=5)
        cfg_large = Config(max_piece_size=60)
        est_small = estimate_resources(300, 44100, 2, cfg_small)
        est_large = estimate_resources(300, 44100, 2, cfg_large)
        assert est_small.num_pieces > est_large.num_pieces


# ===================================================================
# 4. Sample rate handling — resampling flag and internal rate
# ===================================================================

class TestSampleRate:
    """Verify will_resample and that estimates use internal_sample_rate."""

    def test_matching_rate_no_resample(self, default_config):
        est = estimate_resources(60, 44100, 2, default_config)
        assert est.will_resample is False

    def test_different_rate_will_resample(self, default_config):
        est = estimate_resources(60, 48000, 2, default_config)
        assert est.will_resample is True

    def test_resample_adds_memory(self, default_config):
        est_match = estimate_resources(300, 44100, 2, default_config)
        est_resample = estimate_resources(300, 48000, 2, default_config)
        # Both produce the same num_samples at internal rate, but resampling
        # adds one extra track-equivalent to the peak.
        assert est_resample.peak_memory_bytes > est_match.peak_memory_bytes
        track_bytes = _track_bytes(300 * 44100)
        assert est_resample.peak_memory_bytes - est_match.peak_memory_bytes == track_bytes

    def test_estimate_uses_internal_rate_not_source(self, default_config):
        """Memory should be identical for 48 kHz and 96 kHz source — both resample."""
        est_48 = estimate_resources(60, 48000, 2, default_config)
        est_96 = estimate_resources(60, 96000, 2, default_config)
        assert est_48.peak_memory_bytes == est_96.peak_memory_bytes
        assert est_48.num_pieces == est_96.num_pieces

    def test_custom_internal_sample_rate(self):
        cfg = Config(internal_sample_rate=22050)
        est = estimate_resources(60, 22050, 2, cfg)
        num_samples = 60 * 22050
        assert est.peak_memory_bytes == _track_bytes(num_samples) * 2 * _PEAK_TRACK_MULTIPLIER
        assert est.will_resample is False


# ===================================================================
# 5. Channel handling
# ===================================================================

class TestChannels:
    """Mono is upmixed to stereo; >2 channels treated as 2."""

    def test_mono_same_estimate_as_stereo(self, default_config):
        est_mono = estimate_resources(60, 44100, 1, default_config)
        est_stereo = estimate_resources(60, 44100, 2, default_config)
        assert est_mono.peak_memory_bytes == est_stereo.peak_memory_bytes

    def test_surround_treated_as_stereo(self, default_config):
        est_6ch = estimate_resources(60, 44100, 6, default_config)
        est_stereo = estimate_resources(60, 44100, 2, default_config)
        assert est_6ch.peak_memory_bytes == est_stereo.peak_memory_bytes


# ===================================================================
# 6. Preview flag
# ===================================================================

class TestPreview:
    """include_preview adds a predictable memory increment."""

    def test_preview_included_flag(self, default_config):
        est = estimate_resources(60, 44100, 2, default_config, include_preview=True)
        assert est.preview_included is True

    def test_preview_not_included_by_default(self, default_config):
        est = estimate_resources(60, 44100, 2, default_config)
        assert est.preview_included is False

    def test_preview_adds_one_track(self, default_config):
        est_no = estimate_resources(300, 44100, 2, default_config)
        est_yes = estimate_resources(300, 44100, 2, default_config, include_preview=True)
        track_bytes = _track_bytes(300 * 44100)
        assert est_yes.peak_memory_bytes - est_no.peak_memory_bytes == track_bytes

    def test_preview_with_resample(self, default_config):
        """Both preview and resample should stack their overhead."""
        est_base = estimate_resources(300, 44100, 2, default_config)
        est_both = estimate_resources(300, 48000, 2, default_config, include_preview=True)
        track_bytes = _track_bytes(300 * 44100)
        # +1 track for resample, +1 track for preview
        assert est_both.peak_memory_bytes - est_base.peak_memory_bytes == 2 * track_bytes


# ===================================================================
# 7. Edge cases
# ===================================================================

class TestEdgeCases:
    """Boundary and degenerate inputs."""

    def test_zero_duration(self, default_config):
        est = estimate_resources(0, 44100, 2, default_config)
        assert est.peak_memory_bytes == 0
        assert est.processing_weight == 0
        assert est.num_pieces == 0
        assert est.duration_capped is False

    def test_very_short_duration(self, default_config):
        est = estimate_resources(0.001, 44100, 2, default_config)
        assert est.peak_memory_bytes > 0
        assert est.num_pieces >= 1

    def test_fractional_duration(self, default_config):
        est = estimate_resources(10.5, 44100, 2, default_config)
        num_samples = math.ceil(10.5 * 44100)
        assert est.peak_memory_bytes == _track_bytes(num_samples) * 2 * _PEAK_TRACK_MULTIPLIER


# ===================================================================
# 8. Input validation
# ===================================================================

class TestValidation:
    """Invalid inputs raise ValueError."""

    def test_negative_duration(self, default_config):
        with pytest.raises(ValueError, match="duration_seconds"):
            estimate_resources(-1, 44100, 2, default_config)

    def test_zero_sample_rate(self, default_config):
        with pytest.raises(ValueError, match="sample_rate"):
            estimate_resources(60, 0, 2, default_config)

    def test_negative_sample_rate(self, default_config):
        with pytest.raises(ValueError, match="sample_rate"):
            estimate_resources(60, -44100, 2, default_config)

    def test_zero_channels(self, default_config):
        with pytest.raises(ValueError, match="channels"):
            estimate_resources(60, 44100, 0, default_config)

    def test_negative_channels(self, default_config):
        with pytest.raises(ValueError, match="channels"):
            estimate_resources(60, 44100, -1, default_config)


# ===================================================================
# 9. Monotonicity and scaling invariants
# ===================================================================

class TestScaling:
    """Longer / higher-rate audio must produce larger estimates."""

    def test_memory_monotonic_with_duration(self, default_config):
        durations = [30, 60, 120, 300, 600, 900]
        estimates = [estimate_resources(d, 44100, 2, default_config) for d in durations]
        for a, b in zip(estimates, estimates[1:]):
            assert a.peak_memory_bytes <= b.peak_memory_bytes

    def test_processing_weight_monotonic_with_duration(self, default_config):
        durations = [30, 60, 120, 300, 600]
        estimates = [estimate_resources(d, 44100, 2, default_config) for d in durations]
        for a, b in zip(estimates, estimates[1:]):
            assert a.processing_weight < b.processing_weight

    def test_memory_scales_linearly_with_duration(self, default_config):
        """Below max_length, memory is linear in duration."""
        est_1 = estimate_resources(60, 44100, 2, default_config)
        est_2 = estimate_resources(120, 44100, 2, default_config)
        # 2x duration → 2x memory (no capping)
        assert est_2.peak_memory_bytes == pytest.approx(est_1.peak_memory_bytes * 2, abs=_BYTES_PER_SAMPLE)

    def test_processing_weight_increases_with_pieces(self):
        """More pieces (smaller max_piece_size) → higher processing weight."""
        cfg_many = Config(max_piece_size=5)
        cfg_few = Config(max_piece_size=60)
        est_many = estimate_resources(300, 44100, 2, cfg_many)
        est_few = estimate_resources(300, 44100, 2, cfg_few)
        # Same num_samples, but more pieces → higher weight
        assert est_many.processing_weight > est_few.processing_weight
        assert est_many.num_pieces > est_few.num_pieces

    def test_memory_plateaus_after_max_length(self, default_config):
        """Beyond max_length, estimate stays flat (duration_capped=True)."""
        est_15 = estimate_resources(900, 44100, 2, default_config)
        est_30 = estimate_resources(1800, 44100, 2, default_config)
        est_60 = estimate_resources(3600, 44100, 2, default_config)
        assert est_15.peak_memory_bytes == est_30.peak_memory_bytes == est_60.peak_memory_bytes


# ===================================================================
# 10. Purity — determinism and no side-effects
# ===================================================================

class TestPurity:
    """The function must be pure: same inputs → same outputs, always."""

    def test_deterministic(self, default_config):
        results = [estimate_resources(180, 44100, 2, default_config) for _ in range(10)]
        assert len(set(results)) == 1  # all identical

    def test_no_mutation_of_config(self):
        """estimate_resources must not alter the Config object."""
        cfg = Config()
        original_max_length = cfg.max_length
        original_max_piece_size = cfg.max_piece_size
        original_preview_size = cfg.preview_size

        estimate_resources(300, 44100, 2, cfg, include_preview=True)

        assert cfg.max_length == original_max_length
        assert cfg.max_piece_size == original_max_piece_size
        assert cfg.preview_size == original_preview_size

    def test_independent_calls(self, default_config):
        """Two calls with different args must not interfere."""
        est_a = estimate_resources(60, 44100, 2, default_config)
        est_b = estimate_resources(600, 48000, 1, default_config, include_preview=True)
        # Re-call to confirm no shared state
        est_a2 = estimate_resources(60, 44100, 2, default_config)
        assert est_a == est_a2
        assert est_a != est_b


# ===================================================================
# 11. Reasonableness spot-checks
# ===================================================================

class TestReasonableness:
    """Sanity checks: estimates should be in a plausible ballpark."""

    def test_3min_stereo_roughly_100mb_plus(self, default_config):
        """3-min stereo at 44.1 kHz: one track ≈ 60 MB, pipeline ≈ 6× that."""
        est = estimate_resources(180, 44100, 2, default_config)
        # One track: 180 * 44100 * 2 * 8 = ~121 MB
        # Peak: 2 tracks * 6 multiplier = 12 track-equivalents ≈ ~1.45 GB
        assert 500_000_000 < est.peak_memory_bytes < 5_000_000_000

    def test_15min_at_limit(self, default_config):
        """15-minute file (at max_length) should be the biggest uncapped estimate."""
        est = estimate_resources(900, 44100, 2, default_config)
        assert est.duration_capped is False
        # One track: 900 * 44100 * 2 * 8 ≈ 604 MB
        # Peak: ~7.25 GB
        assert est.peak_memory_bytes > 3_000_000_000

    def test_short_clip_is_small(self, default_config):
        """10-second clip should be well under 1 GB."""
        est = estimate_resources(10, 44100, 2, default_config)
        assert est.peak_memory_bytes < 1_000_000_000
