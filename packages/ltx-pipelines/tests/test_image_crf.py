"""Lightweight tests for per-image CRF passthrough in the conditioning pipeline.

These tests verify that the CRF (Constant Rate Factor) specified per image
conditioning is correctly propagated through the entire preprocessing chain,
without requiring any model weights or GPU.
"""

import argparse
from io import BytesIO
from unittest.mock import patch

import numpy as np
import pytest
import torch

from ltx_pipelines.utils.args import ImageAction, ImageConditioningInput
from ltx_pipelines.utils.constants import DEFAULT_IMAGE_CRF
from ltx_pipelines.utils.media_io import encode_single_frame, load_image_and_preprocess, preprocess


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def small_rgb_image() -> np.ndarray:
    """Create a small 64x64 uint8 RGB image for fast round-trip tests."""
    rng = np.random.RandomState(0)
    return rng.randint(0, 256, size=(64, 64, 3), dtype=np.uint8)


@pytest.fixture
def tiny_image_file(tmp_path, small_rgb_image) -> str:
    """Write a small PNG to disk and return its path."""
    from PIL import Image

    path = tmp_path / "test_image.png"
    Image.fromarray(small_rgb_image).save(path)
    return str(path)


# ---------------------------------------------------------------------------
# 1. CLI parsing: ImageAction
# ---------------------------------------------------------------------------


class TestImageActionParsing:
    """Verify ImageAction correctly parses 3-arg and 4-arg invocations."""

    def _parse_image_args(self, values: list[str]) -> ImageConditioningInput:
        """Helper: simulate argparse calling ImageAction with given values."""
        parser = argparse.ArgumentParser()
        parser.add_argument("--image", dest="images", action=ImageAction, nargs="+", default=[])
        args = parser.parse_args(["--image", *values])
        assert len(args.images) == 1
        return args.images[0]

    def test_three_args_uses_default_crf(self, tiny_image_file):
        img = self._parse_image_args([tiny_image_file, "0", "0.8"])
        assert img.path == tiny_image_file
        assert img.frame_idx == 0
        assert img.strength == pytest.approx(0.8)
        assert img.crf == DEFAULT_IMAGE_CRF

    def test_four_args_uses_provided_crf(self, tiny_image_file):
        img = self._parse_image_args([tiny_image_file, "16", "0.9", "10"])
        assert img.crf == 10

    def test_four_args_crf_zero(self, tiny_image_file):
        """CRF=0 means lossless passthrough (no H.264 compression)."""
        img = self._parse_image_args([tiny_image_file, "0", "1.0", "0"])
        assert img.crf == 0

    def test_multiple_images_different_crf(self, tiny_image_file):
        """Each --image invocation can carry its own CRF."""
        parser = argparse.ArgumentParser()
        parser.add_argument("--image", dest="images", action=ImageAction, nargs="+", default=[])
        args = parser.parse_args([
            "--image", tiny_image_file, "0", "0.8",
            "--image", tiny_image_file, "16", "0.9", "5",
        ])
        assert len(args.images) == 2
        assert args.images[0].crf == DEFAULT_IMAGE_CRF
        assert args.images[1].crf == 5

    def test_wrong_arg_count_raises(self, tiny_image_file):
        with pytest.raises(SystemExit):
            self._parse_image_args([tiny_image_file, "0"])

    def test_namedtuple_default_crf(self):
        """ImageConditioningInput can be constructed with 3 args, defaulting crf."""
        img = ImageConditioningInput(path="/tmp/fake.png", frame_idx=0, strength=1.0)
        assert img.crf == DEFAULT_IMAGE_CRF

    def test_namedtuple_explicit_crf(self):
        img = ImageConditioningInput(path="/tmp/fake.png", frame_idx=0, strength=1.0, crf=15)
        assert img.crf == 15


# ---------------------------------------------------------------------------
# 2. preprocess(): CRF is forwarded to encode_single_frame
# ---------------------------------------------------------------------------


class TestPreprocessCrfPassthrough:
    """Verify preprocess() forwards the CRF value to the H.264 encoder."""

    def test_crf_zero_skips_compression(self, small_rgb_image):
        """CRF=0 must return the original array without any encoding."""
        with patch("ltx_pipelines.utils.media_io.encode_single_frame") as mock_enc:
            result = preprocess(small_rgb_image, crf=0)
            mock_enc.assert_not_called()
        assert result is small_rgb_image

    @pytest.mark.parametrize("crf_value", [1, 10, 23, 33, 51])
    def test_crf_forwarded_to_encoder(self, small_rgb_image, crf_value):
        """encode_single_frame must be called with the exact CRF value."""
        captured_crf = []

        def fake_encode(output_file, image_array, crf):
            captured_crf.append(crf)
            # Write a minimal valid MP4 so decode_single_frame can read it back.
            encode_single_frame(output_file, image_array, crf)

        with patch("ltx_pipelines.utils.media_io.encode_single_frame", side_effect=fake_encode):
            preprocess(small_rgb_image, crf=crf_value)

        assert captured_crf == [crf_value]

    def test_default_crf_used_when_omitted(self, small_rgb_image):
        """When crf is not passed, DEFAULT_IMAGE_CRF is used."""
        captured_crf = []

        def fake_encode(output_file, image_array, crf):
            captured_crf.append(crf)
            encode_single_frame(output_file, image_array, crf)

        with patch("ltx_pipelines.utils.media_io.encode_single_frame", side_effect=fake_encode):
            preprocess(small_rgb_image)

        assert captured_crf == [DEFAULT_IMAGE_CRF]


# ---------------------------------------------------------------------------
# 3. End-to-end: load_image_and_preprocess propagates CRF
# ---------------------------------------------------------------------------


class TestLoadImageAndPreprocessCrf:
    """Verify load_image_and_preprocess forwards CRF through to the encoder."""

    def test_custom_crf_reaches_encoder(self, tiny_image_file):
        captured_crf = []
        original_encode = encode_single_frame

        def spy_encode(output_file, image_array, crf):
            captured_crf.append(crf)
            return original_encode(output_file, image_array, crf)

        with patch("ltx_pipelines.utils.media_io.encode_single_frame", side_effect=spy_encode):
            result = load_image_and_preprocess(
                image_path=tiny_image_file,
                height=32,
                width=32,
                dtype=torch.float32,
                device=torch.device("cpu"),
                crf=17,
            )

        assert captured_crf == [17]
        assert result.shape == (1, 3, 1, 32, 32)

    def test_default_crf_when_omitted(self, tiny_image_file):
        captured_crf = []
        original_encode = encode_single_frame

        def spy_encode(output_file, image_array, crf):
            captured_crf.append(crf)
            return original_encode(output_file, image_array, crf)

        with patch("ltx_pipelines.utils.media_io.encode_single_frame", side_effect=spy_encode):
            load_image_and_preprocess(
                image_path=tiny_image_file,
                height=32,
                width=32,
                dtype=torch.float32,
                device=torch.device("cpu"),
            )

        assert captured_crf == [DEFAULT_IMAGE_CRF]

    def test_crf_zero_skips_encoding(self, tiny_image_file):
        with patch("ltx_pipelines.utils.media_io.encode_single_frame") as mock_enc:
            result = load_image_and_preprocess(
                image_path=tiny_image_file,
                height=32,
                width=32,
                dtype=torch.float32,
                device=torch.device("cpu"),
                crf=0,
            )
            mock_enc.assert_not_called()

        assert result.shape == (1, 3, 1, 32, 32)


# ---------------------------------------------------------------------------
# 4. H.264 encode/decode round-trip with CRF
# ---------------------------------------------------------------------------


class TestH264RoundTrip:
    """Verify the actual H.264 encode/decode round-trip respects CRF quality."""

    def test_lower_crf_higher_quality(self, small_rgb_image):
        """Lower CRF should produce output closer to the original image."""
        # Encode with high quality (low CRF)
        buf_hq = BytesIO()
        encode_single_frame(buf_hq, small_rgb_image, crf=5)
        buf_hq.seek(0)
        from ltx_pipelines.utils.media_io import decode_single_frame
        decoded_hq = decode_single_frame(buf_hq)

        # Encode with low quality (high CRF)
        buf_lq = BytesIO()
        encode_single_frame(buf_lq, small_rgb_image, crf=45)
        buf_lq.seek(0)
        decoded_lq = decode_single_frame(buf_lq)

        # Both outputs should have the same shape (even-dimension cropped)
        h, w = small_rgb_image.shape[0] // 2 * 2, small_rgb_image.shape[1] // 2 * 2
        original_cropped = small_rgb_image[:h, :w]

        mse_hq = np.mean((original_cropped.astype(float) - decoded_hq.astype(float)) ** 2)
        mse_lq = np.mean((original_cropped.astype(float) - decoded_lq.astype(float)) ** 2)

        # High-quality (CRF=5) should have lower MSE than low-quality (CRF=45)
        assert mse_hq < mse_lq, (
            f"CRF=5 should produce higher quality (lower MSE) than CRF=45, "
            f"but got MSE_hq={mse_hq:.2f} >= MSE_lq={mse_lq:.2f}"
        )

    def test_crf_zero_passthrough(self, small_rgb_image):
        """preprocess with crf=0 returns the exact original array."""
        result = preprocess(small_rgb_image, crf=0)
        assert result is small_rgb_image
        np.testing.assert_array_equal(result, small_rgb_image)
