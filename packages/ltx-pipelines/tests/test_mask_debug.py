"""Tests for IC-LoRA mask downsampling and debug export.

Uses synthetic tensors only -- no real video or model weights required.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import torch

from ltx_core.types import VideoLatentShape
from ltx_pipelines.iclora_utils import downsample_mask_video_to_latent, export_mask_debug


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_shape(frames: int, height: int, width: int) -> VideoLatentShape:
    return VideoLatentShape(batch=1, channels=128, frames=frames, height=height, width=width)


# ---------------------------------------------------------------------------
# downsample_mask_video_to_latent
# ---------------------------------------------------------------------------

class TestDownsampleMaskVideoToLatent:
    """Core downsampling logic."""

    def test_uniform_mask_preserves_value(self):
        """A uniform 1.0 pixel mask must produce all-1.0 latent tokens."""
        # 9 pixel frames, 3 latent frames (causal: 1 + 8/4), 64x64 -> 4x4
        mask = torch.ones(1, 1, 9, 64, 64)
        shape = _make_shape(frames=3, height=4, width=4)

        result = downsample_mask_video_to_latent(mask, shape)

        assert result.shape == (1, 3 * 4 * 4)
        torch.testing.assert_close(result, torch.ones_like(result))

    def test_uniform_zero_mask(self):
        """A uniform 0.0 pixel mask must produce all-0.0 latent tokens."""
        mask = torch.zeros(1, 1, 9, 64, 64)
        shape = _make_shape(frames=3, height=4, width=4)

        result = downsample_mask_video_to_latent(mask, shape)

        assert result.shape == (1, 3 * 4 * 4)
        torch.testing.assert_close(result, torch.zeros_like(result))

    def test_spatial_half_block(self):
        """Left half = 1, right half = 0 at pixel level.

        With area-interp from 64 -> 4, each latent pixel covers 16 pixel cols.
        Left half (cols 0-31) = 1, right half (cols 32-63) = 0.
        Latent cols 0-1 cover pixel cols 0-31 -> mean = 1.0
        Latent cols 2-3 cover pixel cols 32-63 -> mean = 0.0
        """
        mask = torch.zeros(1, 1, 1, 64, 64)  # single frame
        mask[:, :, :, :, :32] = 1.0  # left half

        shape = _make_shape(frames=1, height=4, width=4)
        result = downsample_mask_video_to_latent(mask, shape)

        grid = result.reshape(1, 1, 4, 4)  # (B, F, H, W)
        # Left 2 cols should be 1, right 2 cols should be 0
        torch.testing.assert_close(grid[:, :, :, :2], torch.ones(1, 1, 4, 2))
        torch.testing.assert_close(grid[:, :, :, 2:], torch.zeros(1, 1, 4, 2))

    def test_temporal_averaging(self):
        """First latent frame = first pixel frame, rest = temporal average."""
        # 5 pixel frames -> 3 latent frames (1 + (5-1)/(3-1) = 1 + 2 per group)
        f_pix, f_lat = 5, 3
        mask = torch.zeros(1, 1, f_pix, 8, 8)
        mask[:, :, 0, :, :] = 1.0  # first frame = 1
        mask[:, :, 1, :, :] = 0.4  # group 1 frames
        mask[:, :, 2, :, :] = 0.6  # group 1 frames
        mask[:, :, 3, :, :] = 0.2  # group 2 frames
        mask[:, :, 4, :, :] = 0.8  # group 2 frames

        shape = _make_shape(frames=f_lat, height=2, width=2)
        result = downsample_mask_video_to_latent(mask, shape)
        grid = result.reshape(1, f_lat, 2, 2)

        # Frame 0: first pixel frame -> 1.0
        torch.testing.assert_close(grid[0, 0], torch.full((2, 2), 1.0))
        # Frame 1: mean(0.4, 0.6) = 0.5
        torch.testing.assert_close(grid[0, 1], torch.full((2, 2), 0.5))
        # Frame 2: mean(0.2, 0.8) = 0.5
        torch.testing.assert_close(grid[0, 2], torch.full((2, 2), 0.5))

    def test_output_shape(self):
        """Output must be flat (B, F*H*W)."""
        mask = torch.rand(2, 1, 9, 64, 64)  # batch=2
        shape = _make_shape(frames=3, height=4, width=8)

        result = downsample_mask_video_to_latent(mask, shape)

        assert result.shape == (2, 3 * 4 * 8)

    def test_single_frame_no_temporal(self):
        """Single pixel frame & single latent frame: spatial downsample only."""
        mask = torch.ones(1, 1, 1, 32, 32) * 0.7
        shape = _make_shape(frames=1, height=4, width=4)

        result = downsample_mask_video_to_latent(mask, shape)

        assert result.shape == (1, 16)
        torch.testing.assert_close(result, torch.full((1, 16), 0.7))


# ---------------------------------------------------------------------------
# export_mask_debug
# ---------------------------------------------------------------------------

class TestExportMaskDebug:
    """Debug export produces correct files and statistics."""

    def test_creates_files(self, tmp_path: Path):
        """Export should produce per-frame PNGs and stats.json."""
        pytest.importorskip("matplotlib")

        mask = torch.ones(1, 1, 9, 64, 64) * 0.5
        shape = _make_shape(frames=3, height=4, width=4)

        out = export_mask_debug(mask, shape, tmp_path / "debug")

        assert (out / "stats.json").is_file()
        frames_dir = out / "frames"
        assert frames_dir.is_dir()
        pngs = sorted(frames_dir.glob("*.png"))
        assert len(pngs) == 3  # one per latent frame

    def test_stats_values_uniform(self, tmp_path: Path):
        """Uniform 0.5 mask: stats should reflect that."""
        pytest.importorskip("matplotlib")

        mask = torch.ones(1, 1, 9, 64, 64) * 0.5
        shape = _make_shape(frames=3, height=4, width=4)

        export_mask_debug(mask, shape, tmp_path / "debug")

        stats = json.loads((tmp_path / "debug" / "stats.json").read_text())
        assert stats["latent_shape"] == {"frames": 3, "height": 4, "width": 4}
        assert stats["total_tokens"] == 3 * 4 * 4
        assert stats["attention_strength"] is None
        assert stats["min"] == pytest.approx(0.5, abs=1e-4)
        assert stats["max"] == pytest.approx(0.5, abs=1e-4)
        assert stats["mean"] == pytest.approx(0.5, abs=1e-4)
        assert stats["nonzero_fraction"] == pytest.approx(1.0)

    def test_stats_with_strength(self, tmp_path: Path):
        """Strength multiplier should scale all stats values."""
        pytest.importorskip("matplotlib")

        mask = torch.ones(1, 1, 9, 64, 64)
        shape = _make_shape(frames=3, height=4, width=4)

        export_mask_debug(mask, shape, tmp_path / "debug", attention_strength=0.8)

        stats = json.loads((tmp_path / "debug" / "stats.json").read_text())
        assert stats["attention_strength"] == 0.8
        assert stats["max"] == pytest.approx(0.8, abs=1e-4)
        assert stats["mean"] == pytest.approx(0.8, abs=1e-4)

    def test_per_frame_mean(self, tmp_path: Path):
        """per_frame_mean should capture temporal variation."""
        pytest.importorskip("matplotlib")

        # 5 pixel frames -> 3 latent frames; varying values per group
        mask = torch.zeros(1, 1, 5, 8, 8)
        mask[:, :, 0, :, :] = 1.0
        mask[:, :, 1, :, :] = 0.4
        mask[:, :, 2, :, :] = 0.6
        mask[:, :, 3, :, :] = 0.2
        mask[:, :, 4, :, :] = 0.8

        shape = _make_shape(frames=3, height=2, width=2)
        export_mask_debug(mask, shape, tmp_path / "debug")

        stats = json.loads((tmp_path / "debug" / "stats.json").read_text())
        pfm = stats["per_frame_mean"]
        assert len(pfm) == 1  # batch=1
        assert len(pfm[0]) == 3  # 3 latent frames
        assert pfm[0][0] == pytest.approx(1.0, abs=1e-4)  # first frame
        assert pfm[0][1] == pytest.approx(0.5, abs=1e-4)  # mean(0.4, 0.6)
        assert pfm[0][2] == pytest.approx(0.5, abs=1e-4)  # mean(0.2, 0.8)

    def test_batch_prefix(self, tmp_path: Path):
        """Batch > 1 should produce prefixed filenames."""
        pytest.importorskip("matplotlib")

        mask = torch.ones(2, 1, 1, 16, 16)
        shape = _make_shape(frames=1, height=2, width=2)

        out = export_mask_debug(mask, shape, tmp_path / "debug")

        pngs = sorted((out / "frames").glob("*.png"))
        assert len(pngs) == 2  # 2 batches x 1 frame
        names = [p.name for p in pngs]
        assert names == ["b0_frame_000.png", "b1_frame_000.png"]
