"""Tests for IC-LoRA reference video conditioning validation.

These tests do NOT require model weights -- the VAE encoder is replaced with a
lightweight stub that returns a fixed-shape latent tensor.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import torch

from ltx_pipelines.iclora_utils import append_ic_lora_reference_video_conditionings


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_fake_video(frames: int, height: int = 64, width: int = 64) -> torch.Tensor:
    """Return a (1, 3, F, H, W) tensor in [-1, 1] -- mimics video_preprocess output."""
    return torch.randn(1, 3, frames, height, width)


def _make_fake_encoder(latent_channels: int = 128, spatial_down: int = 8, temporal_down: int = 8):
    """Return a mock VideoEncoder whose __call__ returns a deterministic latent shape."""

    def _encode(video: torch.Tensor) -> torch.Tensor:
        b, c, f, h, w = video.shape
        lat_f = max(1, (f - 1) // temporal_down + 1)
        lat_h = h // spatial_down
        lat_w = w // spatial_down
        return torch.randn(b, latent_channels, lat_f, lat_h, lat_w)

    encoder = MagicMock()
    encoder.side_effect = _encode
    return encoder


def _base_kwargs(num_frames: int = 9):
    return {
        "height": 64,
        "width": 64,
        "num_frames": num_frames,
        "video_encoder": _make_fake_encoder(),
        "dtype": torch.float32,
        "device": torch.device("cpu"),
        "reference_downscale_factor": 1,
        "conditioning_attention_strength": 1.0,
        "conditioning_attention_mask": None,
    }


# ---------------------------------------------------------------------------
# Tests: validation errors
# ---------------------------------------------------------------------------


class TestReferenceVideoValidation:
    """Guard-rails for broken / too-short reference videos."""

    def test_empty_video_raises_with_path(self):
        """A reference video that decodes to 0 frames must raise a clear ValueError."""
        conditionings: list = []

        with (
            patch(
                "ltx_pipelines.iclora_utils.video_preprocess",
                side_effect=ValueError("video_preprocess received an empty frame generator; no frames were decoded from the source."),
            ),
            patch("ltx_pipelines.iclora_utils.decode_video_by_frame", return_value=iter([])),
        ):
            with pytest.raises(ValueError, match=r"index 0.*broken\.mp4.*0 usable frames"):
                append_ic_lora_reference_video_conditionings(
                    conditionings,
                    video_conditioning=[("broken.mp4", 1.0)],
                    **_base_kwargs(),
                )

    def test_short_video_raises_with_path_and_counts(self):
        """A reference video with fewer frames than requested must raise with counts."""
        conditionings: list = []
        num_frames = 17  # request 17 frames

        # Simulate a video that only has 5 decodable frames.
        short_video = _make_fake_video(frames=5)

        with (
            patch("ltx_pipelines.iclora_utils.video_preprocess", return_value=short_video),
            patch("ltx_pipelines.iclora_utils.decode_video_by_frame", return_value=iter([torch.zeros(1, 64, 64, 3)])),
        ):
            with pytest.raises(ValueError, match=r"index 0.*short\.mp4.*5 frame.*17"):
                append_ic_lora_reference_video_conditionings(
                    conditionings,
                    video_conditioning=[("short.mp4", 1.0)],
                    **_base_kwargs(num_frames=num_frames),
                )

    def test_second_reference_empty_raises_with_index(self):
        """When the *second* reference video is broken, the error must mention index 1."""
        conditionings: list = []
        good_video = _make_fake_video(frames=9)

        call_count = {"n": 0}

        def fake_preprocess(gen, h, w, dtype, device):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return good_video
            raise ValueError("video_preprocess received an empty frame generator; no frames were decoded from the source.")

        with (
            patch("ltx_pipelines.iclora_utils.video_preprocess", side_effect=fake_preprocess),
            patch("ltx_pipelines.iclora_utils.decode_video_by_frame", return_value=iter([torch.zeros(1, 64, 64, 3)])),
        ):
            with pytest.raises(ValueError, match=r"index 1.*broken_second\.mp4"):
                append_ic_lora_reference_video_conditionings(
                    conditionings,
                    video_conditioning=[("good.mp4", 1.0), ("broken_second.mp4", 1.0)],
                    **_base_kwargs(),
                )


# ---------------------------------------------------------------------------
# Tests: normal behaviour is preserved
# ---------------------------------------------------------------------------


class TestReferenceVideoNormalBehavior:
    """Ensure the guard-rails do not break the happy path."""

    def test_single_reference_succeeds(self):
        """A valid reference video produces exactly one conditioning item."""
        conditionings: list = []
        video = _make_fake_video(frames=9)

        with (
            patch("ltx_pipelines.iclora_utils.video_preprocess", return_value=video),
            patch("ltx_pipelines.iclora_utils.decode_video_by_frame", return_value=iter([torch.zeros(1, 64, 64, 3)])),
        ):
            append_ic_lora_reference_video_conditionings(
                conditionings,
                video_conditioning=[("good.mp4", 1.0)],
                **_base_kwargs(),
            )

        assert len(conditionings) == 1

    def test_multiple_references_succeeds(self):
        """Multiple valid references each produce a conditioning item."""
        conditionings: list = []
        video = _make_fake_video(frames=9)

        with (
            patch("ltx_pipelines.iclora_utils.video_preprocess", return_value=video),
            patch("ltx_pipelines.iclora_utils.decode_video_by_frame", return_value=iter([torch.zeros(1, 64, 64, 3)])),
        ):
            append_ic_lora_reference_video_conditionings(
                conditionings,
                video_conditioning=[("ref_a.mp4", 1.0), ("ref_b.mp4", 0.8)],
                **_base_kwargs(),
            )

        assert len(conditionings) == 2

    def test_attention_mask_path_preserved(self):
        """When conditioning_attention_mask is provided, the wrapper is applied."""
        conditionings: list = []
        num_frames = 9
        video = _make_fake_video(frames=num_frames)

        # Build a pixel-space mask: (B=1, 1, F=9, H=64, W=64), all ones.
        attn_mask = torch.ones(1, 1, num_frames, 64, 64)

        with (
            patch("ltx_pipelines.iclora_utils.video_preprocess", return_value=video),
            patch("ltx_pipelines.iclora_utils.decode_video_by_frame", return_value=iter([torch.zeros(1, 64, 64, 3)])),
        ):
            append_ic_lora_reference_video_conditionings(
                conditionings,
                video_conditioning=[("masked_ref.mp4", 1.0)],
                **{
                    **_base_kwargs(num_frames=num_frames),
                    "conditioning_attention_mask": attn_mask,
                    "conditioning_attention_strength": 0.5,
                },
            )

        assert len(conditionings) == 1
        # The conditioning should be wrapped in an attention-strength wrapper.
        from ltx_core.conditioning import ConditioningItemAttentionStrengthWrapper
        assert isinstance(conditionings[0], ConditioningItemAttentionStrengthWrapper)

    def test_scalar_attention_strength_preserved(self):
        """When only conditioning_attention_strength < 1.0 (no mask), wrapper is applied."""
        conditionings: list = []
        video = _make_fake_video(frames=9)

        with (
            patch("ltx_pipelines.iclora_utils.video_preprocess", return_value=video),
            patch("ltx_pipelines.iclora_utils.decode_video_by_frame", return_value=iter([torch.zeros(1, 64, 64, 3)])),
        ):
            append_ic_lora_reference_video_conditionings(
                conditionings,
                video_conditioning=[("weak_ref.mp4", 1.0)],
                **{**_base_kwargs(), "conditioning_attention_strength": 0.7},
            )

        assert len(conditionings) == 1
        from ltx_core.conditioning import ConditioningItemAttentionStrengthWrapper
        assert isinstance(conditionings[0], ConditioningItemAttentionStrengthWrapper)

    def test_no_attention_wrapper_when_strength_is_one(self):
        """With strength=1.0 and no mask, the raw conditioning item is used (no wrapper)."""
        conditionings: list = []
        video = _make_fake_video(frames=9)

        with (
            patch("ltx_pipelines.iclora_utils.video_preprocess", return_value=video),
            patch("ltx_pipelines.iclora_utils.decode_video_by_frame", return_value=iter([torch.zeros(1, 64, 64, 3)])),
        ):
            append_ic_lora_reference_video_conditionings(
                conditionings,
                video_conditioning=[("full_ref.mp4", 1.0)],
                **_base_kwargs(),
            )

        assert len(conditionings) == 1
        from ltx_core.conditioning import (
            ConditioningItemAttentionStrengthWrapper,
            VideoConditionByReferenceLatent,
        )
        assert isinstance(conditionings[0], VideoConditionByReferenceLatent)
        assert not isinstance(conditionings[0], ConditioningItemAttentionStrengthWrapper)
