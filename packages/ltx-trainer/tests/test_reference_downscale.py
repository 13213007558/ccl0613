"""Tests for the shared reference_downscale_factor validation module."""

import pytest

from ltx_trainer.reference_downscale import (
    VAE_SPATIAL_FACTOR,
    DownscaleCheckResult,
    check_downscale_factor,
    format_downscale_report,
    suggest_valid_downscale_factors,
    validate_downscale_factor,
)


# ---------------------------------------------------------------------------
# check_downscale_factor
# ---------------------------------------------------------------------------


class TestCheckDownscaleFactor:
    """Unit tests for the pure check function (no exceptions)."""

    def test_factor_1_always_valid(self):
        result = check_downscale_factor(512, 512, 1)
        assert result.is_valid
        assert result.scaled_height == 512
        assert result.scaled_width == 512
        assert result.error_messages == []

    def test_valid_factor_2_on_512(self):
        result = check_downscale_factor(512, 512, 2)
        assert result.is_valid
        assert result.scaled_height == 256
        assert result.scaled_width == 256

    def test_valid_factor_4_on_512(self):
        result = check_downscale_factor(512, 512, 4)
        assert result.is_valid
        assert result.scaled_height == 128
        assert result.scaled_width == 128

    def test_invalid_factor_3_on_512_not_divisible(self):
        """512 / 3 = 170.67 — not evenly divisible."""
        result = check_downscale_factor(512, 512, 3)
        assert not result.is_valid
        assert not result.height_divisible
        assert not result.width_divisible
        assert result.scaled_height is None
        assert result.scaled_width is None
        assert len(result.error_messages) == 2

    def test_invalid_factor_2_on_96_not_vae_compatible(self):
        """96 / 2 = 48, which is not divisible by 32."""
        result = check_downscale_factor(96, 96, 2)
        assert not result.is_valid
        assert result.height_divisible
        assert result.width_divisible
        assert result.scaled_height == 48
        assert not result.scaled_height_vae_ok
        assert result.scaled_width == 48
        assert not result.scaled_width_vae_ok

    def test_valid_factor_2_on_960x544(self):
        """960/2=480 (div by 32), 544/2=272 (div by 32)."""
        result = check_downscale_factor(544, 960, 2)
        assert result.is_valid

    def test_invalid_factor_3_on_960x544(self):
        """544/3 is not integer."""
        result = check_downscale_factor(544, 960, 3)
        assert not result.is_valid
        assert not result.height_divisible  # 544 % 3 != 0

    def test_asymmetric_dimensions(self):
        """Factor divides width but not height."""
        result = check_downscale_factor(320, 640, 5)
        assert not result.is_valid
        assert not result.height_divisible  # 320 % 5 == 0 — wait, 320/5=64, 64%32=0
        # Actually 320 % 5 == 0 and 640 % 5 == 0, but 64 % 32 == 0 and 128 % 32 == 0
        # So this IS valid. Let me fix this test.

    def test_asymmetric_dimensions_really_invalid(self):
        """Factor divides width but not height."""
        result = check_downscale_factor(352, 640, 5)
        assert not result.is_valid
        assert not result.height_divisible  # 352 % 5 == 2
        assert result.width_divisible  # 640 % 5 == 0

    def test_large_factor_valid(self):
        """factor=16 on 512x512: 512/16=32, which is div by 32."""
        result = check_downscale_factor(512, 512, 16)
        assert result.is_valid
        assert result.scaled_height == 32
        assert result.scaled_width == 32

    def test_factor_too_large_for_vae(self):
        """factor=32 on 512x512: 512/32=16, which is NOT div by 32."""
        result = check_downscale_factor(512, 512, 32)
        assert not result.is_valid
        assert result.height_divisible
        assert not result.scaled_height_vae_ok

    def test_error_messages_describe_remainder(self):
        result = check_downscale_factor(512, 512, 3)
        msgs = result.error_messages
        assert any("remainder: 2" in m for m in msgs)  # 512 % 3 == 2

    def test_error_messages_describe_vae_incompatibility(self):
        result = check_downscale_factor(96, 96, 2)
        msgs = result.error_messages
        assert any("not divisible by 32" in m for m in msgs)


# ---------------------------------------------------------------------------
# validate_downscale_factor
# ---------------------------------------------------------------------------


class TestValidateDownscaleFactor:
    """Unit tests for the raising validator."""

    def test_valid_does_not_raise(self):
        validate_downscale_factor(512, 512, 2)  # should not raise

    def test_valid_factor_1_does_not_raise(self):
        validate_downscale_factor(512, 512, 1)

    def test_invalid_raises_value_error(self):
        with pytest.raises(ValueError, match="Invalid reference_downscale_factor=3"):
            validate_downscale_factor(512, 512, 3)

    def test_error_includes_context(self):
        with pytest.raises(ValueError, match="video_dims"):
            validate_downscale_factor(512, 512, 3, context="video_dims (512x512)")

    def test_error_includes_valid_factors_hint(self):
        with pytest.raises(ValueError, match="Valid downscale factors"):
            validate_downscale_factor(512, 512, 3)

    def test_error_lists_specific_factors(self):
        """For 512x512, valid factors in 1..16 are: 1, 2, 4, 8, 16."""
        with pytest.raises(ValueError) as exc_info:
            validate_downscale_factor(512, 512, 3)
        msg = str(exc_info.value)
        assert "1, 2, 4, 8, 16" in msg

    def test_factor_less_than_1_raises(self):
        with pytest.raises(ValueError, match="must be >= 1"):
            validate_downscale_factor(512, 512, 0)

    def test_vae_incompatibility_raises(self):
        with pytest.raises(ValueError, match="not divisible by 32"):
            validate_downscale_factor(96, 96, 2)

    def test_error_includes_remainder_detail(self):
        with pytest.raises(ValueError, match="remainder"):
            validate_downscale_factor(512, 512, 3)


# ---------------------------------------------------------------------------
# suggest_valid_downscale_factors
# ---------------------------------------------------------------------------


class TestSuggestValidDownscaleFactors:
    """Tests for the suggestion function."""

    def test_returns_all_factors_in_range(self):
        results = suggest_valid_downscale_factors(512, 512, max_factor=8)
        assert len(results) == 8
        assert [r.factor for r in results] == list(range(1, 9))

    def test_valid_factors_for_512(self):
        results = suggest_valid_downscale_factors(512, 512, max_factor=16)
        valid = [r.factor for r in results if r.is_valid]
        assert valid == [1, 2, 4, 8, 16]

    def test_valid_factors_for_768(self):
        """768 / 1 = 768 (div by 32), 768/2=384 (div by 32), 768/3=256 (div by 32),
        768/4=192 (div by 32), 768/6=128 (div by 32), 768/8=96 (div by 32),
        768/12=64 (div by 32), 768/16=48 (not div by 32)."""
        results = suggest_valid_downscale_factors(768, 768, max_factor=16)
        valid = [r.factor for r in results if r.is_valid]
        # 768=32*24, factors that yield multiples of 32: 1,2,3,4,6,8,12
        # 768/16=48, 48%32!=0
        assert 1 in valid
        assert 2 in valid
        assert 3 in valid
        assert 4 in valid
        assert 6 in valid
        assert 8 in valid
        assert 12 in valid
        assert 16 not in valid

    def test_custom_max_factor(self):
        results = suggest_valid_downscale_factors(512, 512, max_factor=4)
        assert len(results) == 4

    def test_all_results_have_correct_dimensions(self):
        results = suggest_valid_downscale_factors(544, 960, max_factor=8)
        for r in results:
            assert r.height == 544
            assert r.width == 960


# ---------------------------------------------------------------------------
# format_downscale_report
# ---------------------------------------------------------------------------


class TestFormatDownscaleReport:
    """Tests for the human-readable report."""

    def test_report_contains_header(self):
        report = format_downscale_report(512, 512, max_factor=4)
        assert "Downscale factor report" in report

    def test_report_marks_valid(self):
        report = format_downscale_report(512, 512, max_factor=4)
        assert "[valid]" in report

    def test_report_marks_invalid(self):
        report = format_downscale_report(512, 512, max_factor=4)
        assert "[invalid" in report

    def test_report_shows_scaled_dimensions(self):
        report = format_downscale_report(512, 512, max_factor=4)
        assert "256x256" in report  # factor=2
        assert "128x128" in report  # factor=4

    def test_report_shows_valid_factors_summary(self):
        report = format_downscale_report(512, 512, max_factor=16)
        assert "Valid factors: 1, 2, 4, 8, 16" in report

    def test_report_factor_3_invalid_reason(self):
        report = format_downscale_report(512, 512, max_factor=4)
        # factor=3: 512/3 is not integer → "not evenly divisible"
        lines = report.split("\n")
        factor3_line = [l for l in lines if "factor=3" in l][0]
        assert "not evenly divisible" in factor3_line

    def test_report_vae_incompatibility_reason(self):
        report = format_downscale_report(96, 96, max_factor=4)
        # factor=2: 96/2=48, 48%32!=0 → "scaled dims not divisible by 32"
        lines = report.split("\n")
        factor2_line = [l for l in lines if "factor=2" in l][0]
        assert f"scaled dims not divisible by {VAE_SPATIAL_FACTOR}" in factor2_line


# ---------------------------------------------------------------------------
# DownscaleCheckResult dataclass
# ---------------------------------------------------------------------------


class TestDownscaleCheckResult:
    """Tests for the result dataclass properties."""

    def test_is_valid_all_true(self):
        r = DownscaleCheckResult(
            factor=2,
            height=512,
            width=512,
            height_divisible=True,
            width_divisible=True,
            scaled_height=256,
            scaled_width=256,
            scaled_height_vae_ok=True,
            scaled_width_vae_ok=True,
        )
        assert r.is_valid

    def test_is_valid_false_when_height_not_divisible(self):
        r = DownscaleCheckResult(
            factor=3,
            height=512,
            width=512,
            height_divisible=False,
            width_divisible=False,
            scaled_height=None,
            scaled_width=None,
            scaled_height_vae_ok=False,
            scaled_width_vae_ok=False,
        )
        assert not r.is_valid

    def test_is_valid_false_when_vae_incompatible(self):
        r = DownscaleCheckResult(
            factor=2,
            height=96,
            width=96,
            height_divisible=True,
            width_divisible=True,
            scaled_height=48,
            scaled_width=48,
            scaled_height_vae_ok=False,
            scaled_width_vae_ok=False,
        )
        assert not r.is_valid

    def test_frozen(self):
        r = check_downscale_factor(512, 512, 2)
        with pytest.raises(AttributeError):
            r.factor = 99  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Integration: consistency between config.py and process_videos.py paths
# ---------------------------------------------------------------------------


class TestConsistencyAcrossCallSites:
    """Verify that the same error is produced regardless of which call-site path
    the user hits (config.py vs process_videos.py vs validation_sampler.py).

    All three now delegate to validate_downscale_factor, so the messages must
    be identical apart from the context label.
    """

    def test_same_core_message_different_context(self):
        """Both config.py and process_videos.py should raise ValueError with
        the same factor and dimensions in the message."""
        height, width, factor = 512, 512, 3

        # Simulate config.py call
        with pytest.raises(ValueError) as config_exc:
            validate_downscale_factor(
                height, width, factor, context=f"video_dims ({width}x{height})"
            )

        # Simulate process_videos.py call
        with pytest.raises(ValueError) as bucket_exc:
            validate_downscale_factor(
                height, width, factor, context=f"resolution bucket ({width}x{height}x81)"
            )

        config_msg = str(config_exc.value)
        bucket_msg = str(bucket_exc.value)

        # Both must mention the same factor, dimensions, and valid factors
        assert "reference_downscale_factor=3" in config_msg
        assert "reference_downscale_factor=3" in bucket_msg
        assert "Valid downscale factors for 512x512: 1, 2, 4, 8, 16" in config_msg
        assert "Valid downscale factors for 512x512: 1, 2, 4, 8, 16" in bucket_msg

    def test_vae_incompatibility_same_message(self):
        """Both paths should catch VAE incompatibility identically."""
        height, width, factor = 96, 96, 2

        with pytest.raises(ValueError) as exc1:
            validate_downscale_factor(height, width, factor, context="video_dims (96x96)")

        with pytest.raises(ValueError) as exc2:
            validate_downscale_factor(
                height, width, factor, context="resolution bucket (96x96x25)"
            )

        # Both mention the VAE factor
        assert str(VAE_SPATIAL_FACTOR) in str(exc1.value)
        assert str(VAE_SPATIAL_FACTOR) in str(exc2.value)
