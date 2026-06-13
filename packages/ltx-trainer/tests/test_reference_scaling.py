"""Tests for ltx_trainer.reference_scaling - the shared reference-downscale validation/hints.

These cover the legality rule for downscale factors, the actionable error wording, and that the
dataset-preprocessing path and the training-config path produce consistent messages.
"""

import pytest

from ltx_trainer.reference_scaling import (
    format_valid_factors_hint,
    valid_downscale_factors,
    validate_downscale_factor,
    validate_reference_buckets,
)


def test_valid_downscale_factors_square_768() -> None:
    factors = valid_downscale_factors(768, 768)
    assert factors[0] == 1
    # 2 -> 384x384 and 24 -> 32x32 both stay divisible by 32.
    assert 2 in factors
    assert 24 in factors
    # 5 does not divide 768; 48 -> 16x16 is not divisible by 32.
    assert 5 not in factors
    assert 48 not in factors
    # Every returned factor keeps the downscaled dimensions divisible by 32.
    assert all((768 // f) % 32 == 0 for f in factors)


def test_valid_downscale_factors_default_video_dims_only_one() -> None:
    # The default validation video_dims is 960x544; 544 = 32 * 17, so no factor > 1 is legal.
    assert valid_downscale_factors(960, 544) == [1]


def test_validate_downscale_factor_factor_one_always_ok() -> None:
    # A factor of 1 (no downscaling) is always valid, even when no larger factor would be.
    validate_downscale_factor(960, 544, 1, source="video_dims", factor_name="reference_downscale_factor")


def test_validate_downscale_factor_valid_passes() -> None:
    validate_downscale_factor(768, 768, 2, source="video_dims", factor_name="reference_downscale_factor")


def test_validate_downscale_factor_below_one_raises() -> None:
    with pytest.raises(ValueError, match="must be >= 1"):
        validate_downscale_factor(768, 768, 0, source="video_dims", factor_name="reference_downscale_factor")


def test_validate_downscale_factor_indivisible_raises() -> None:
    with pytest.raises(ValueError, match="does not evenly divide"):
        validate_downscale_factor(768, 768, 5, source="video_dims", factor_name="reference_downscale_factor")


def test_validate_downscale_factor_scaled_not_divisible_by_32_raises() -> None:
    # 544 / 2 = 272 and 272 % 32 == 16, so the downscaled dimension is not encodable.
    with pytest.raises(ValueError, match="not divisible by 32"):
        validate_downscale_factor(960, 544, 2, source="video_dims", factor_name="reference_downscale_factor")


def test_hint_lists_factors_when_available() -> None:
    hint = format_valid_factors_hint(768, 768, factor_name="--reference-downscale-factor")
    assert "Valid downscale factors for 768x768 are:" in hint
    assert "--reference-downscale-factor" in hint


def test_hint_when_no_factor_available() -> None:
    hint = format_valid_factors_hint(960, 544, factor_name="reference_downscale_factor")
    assert "No downscale factor greater than 1 is valid for 960x544" in hint
    assert "set reference_downscale_factor to 1" in hint


def test_validate_reference_buckets_multiple_buckets_raises() -> None:
    buckets = [(49, 768, 768), (25, 512, 512)]
    with pytest.raises(ValueError, match="only a single resolution bucket"):
        validate_reference_buckets(buckets, 2, factor_name="--reference-downscale-factor")


def test_validate_reference_buckets_single_bucket_valid() -> None:
    validate_reference_buckets([(49, 768, 768)], 2, factor_name="--reference-downscale-factor")


def test_validate_reference_buckets_factor_one_allows_multiple() -> None:
    # Factor 1 is a no-op, so the single-bucket restriction does not apply.
    validate_reference_buckets([(49, 768, 768), (25, 512, 512)], 1, factor_name="--reference-downscale-factor")


def test_consistent_wording_between_config_and_preprocessing() -> None:
    # The two callers differ only in ``source`` and ``factor_name``; the core diagnostic and the
    # "valid factors" hint must be identical so users see consistent errors across both paths.
    with pytest.raises(ValueError, match="does not evenly divide") as config_err:
        validate_downscale_factor(768, 768, 5, source="video_dims", factor_name="reference_downscale_factor")
    with pytest.raises(ValueError, match="does not evenly divide") as preprocess_err:
        validate_downscale_factor(
            768,
            768,
            5,
            source="resolution bucket 768x768x49",
            factor_name="--reference-downscale-factor",
        )

    for message in (str(config_err.value), str(preprocess_err.value)):
        assert "does not evenly divide" in message
        assert "a downscale factor must divide both width and height exactly." in message
        assert "Valid downscale factors for 768x768 are:" in message
