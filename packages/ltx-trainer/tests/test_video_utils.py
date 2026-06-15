"""Tests for video_utils.save_video format detection and ambiguity handling."""

import tempfile
from pathlib import Path

import pytest
import torch

from ltx_trainer.video_utils import read_video, save_video


@pytest.fixture
def temp_dir():
    """Provide a temporary directory for test outputs."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


class TestSaveVideoFormatDetection:
    """Test auto-detection and explicit format specification."""

    def test_fchw_explicit_format(self, temp_dir):
        """Explicit video_format='FCHW' should be trusted."""
        # [F=3, C=3, H=8, W=8] - ambiguous shape
        video_fchw = torch.rand(3, 3, 8, 8)
        output_path = temp_dir / "test_fchw.mp4"

        save_video(video_fchw, output_path, fps=24, video_format="FCHW")

        assert output_path.exists()
        # Read back and verify shape
        video_read, _ = read_video(output_path)
        assert video_read.shape[0] == 3  # 3 frames
        assert video_read.shape[1] == 3  # 3 channels

    def test_cfhw_explicit_format(self, temp_dir):
        """Explicit video_format='CFHW' should be trusted."""
        # [C=3, F=3, H=8, W=8] - ambiguous shape
        video_cfhw = torch.rand(3, 3, 8, 8)
        output_path = temp_dir / "test_cfhw.mp4"

        save_video(video_cfhw, output_path, fps=24, video_format="CFHW")

        assert output_path.exists()
        # Read back and verify shape
        video_read, _ = read_video(output_path)
        assert video_read.shape[0] == 3  # 3 frames
        assert video_read.shape[1] == 3  # 3 channels

    def test_fchw_unambiguous_auto(self, temp_dir):
        """Auto-detection should work for unambiguous FCHW (F > 3)."""
        # [F=5, C=3, H=8, W=8] - unambiguous
        video_fchw = torch.rand(5, 3, 8, 8)
        output_path = temp_dir / "test_fchw_auto.mp4"

        save_video(video_fchw, output_path, fps=24)

        assert output_path.exists()
        video_read, _ = read_video(output_path)
        assert video_read.shape[0] == 5  # 5 frames

    def test_cfhw_unambiguous_auto(self, temp_dir):
        """Auto-detection should work for unambiguous CFHW (F > 3)."""
        # [C=3, F=5, H=8, W=8] - unambiguous
        video_cfhw = torch.rand(3, 5, 8, 8)
        output_path = temp_dir / "test_cfhw_auto.mp4"

        save_video(video_cfhw, output_path, fps=24)

        assert output_path.exists()
        video_read, _ = read_video(output_path)
        assert video_read.shape[0] == 5  # 5 frames


class TestAmbiguityHandling:
    """Test handling of ambiguous [3, 3, H, W] tensors."""

    def test_ambiguous_default_warns(self, temp_dir):
        """Default behavior: warn on ambiguous input but proceed with FCHW assumption."""
        video = torch.rand(3, 3, 8, 8)
        output_path = temp_dir / "test_ambiguous.mp4"

        with pytest.warns(UserWarning, match="Ambiguous video tensor shape"):
            save_video(video, output_path, fps=24)

        assert output_path.exists()

    def test_ambiguous_strict_raises(self, temp_dir):
        """Strict mode: raise error on ambiguous input."""
        video = torch.rand(3, 3, 8, 8)
        output_path = temp_dir / "test_ambiguous_strict.mp4"

        with pytest.raises(ValueError, match="Ambiguous video tensor shape"):
            save_video(video, output_path, fps=24, strict=True)

    def test_ambiguous_strict_with_explicit_format(self, temp_dir):
        """Strict mode with explicit format should work."""
        video_fchw = torch.rand(3, 3, 8, 8)
        video_cfhw = torch.rand(3, 3, 8, 8)

        output_fchw = temp_dir / "test_strict_fchw.mp4"
        output_cfhw = temp_dir / "test_strict_cfhw.mp4"

        # Both should work without warnings or errors
        save_video(video_fchw, output_fchw, fps=24, video_format="FCHW", strict=True)
        save_video(video_cfhw, output_cfhw, fps=24, video_format="CFHW", strict=True)

        assert output_fchw.exists()
        assert output_cfhw.exists()


class TestEdgeCases:
    """Test various edge cases."""

    def test_single_frame_fchw(self, temp_dir):
        """Single frame FCHW tensor."""
        video = torch.rand(1, 3, 8, 8)
        output_path = temp_dir / "test_single_fchw.mp4"

        save_video(video, output_path, fps=24, video_format="FCHW")

        assert output_path.exists()
        video_read, _ = read_video(output_path)
        assert video_read.shape[0] == 1

    def test_single_frame_cfhw(self, temp_dir):
        """Single frame CFHW tensor."""
        video = torch.rand(3, 1, 8, 8)
        output_path = temp_dir / "test_single_cfhw.mp4"

        save_video(video, output_path, fps=24, video_format="CFHW")

        assert output_path.exists()
        video_read, _ = read_video(output_path)
        assert video_read.shape[0] == 1

    def test_uint8_input(self, temp_dir):
        """Test uint8 input (0-255 range)."""
        video = torch.randint(0, 256, (5, 3, 8, 8), dtype=torch.uint8)
        output_path = temp_dir / "test_uint8.mp4"

        save_video(video, output_path, fps=24, video_format="FCHW")

        assert output_path.exists()


class TestValueRange:
    """Test different value ranges."""

    def test_float_0_1_range(self, temp_dir):
        """Float tensor in [0, 1] range."""
        video = torch.rand(5, 3, 8, 8)
        output_path = temp_dir / "test_float_01.mp4"

        save_video(video, output_path, fps=24, video_format="FCHW")

        assert output_path.exists()

    def test_float_0_255_range(self, temp_dir):
        """Float tensor in [0, 255] range."""
        video = torch.rand(5, 3, 8, 8) * 255
        output_path = temp_dir / "test_float_255.mp4"

        save_video(video, output_path, fps=24, video_format="FCHW")

        assert output_path.exists()
