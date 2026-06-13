import argparse
import cv2
import numpy as np
import os
import pytest

# Functions under test are in a script (not a package module), so we import
# by manipulating sys.path / importlib.
import importlib
import sys

_script_dir = os.path.join(os.path.dirname(__file__), '..', '..', 'scripts', 'metrics')
_script_dir = os.path.abspath(_script_dir)
if _script_dir not in sys.path:
    sys.path.insert(0, _script_dir)

import calculate_psnr_ssim as cps  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_img(path, color=(128, 128, 128), size=(16, 16)):
    """Write a tiny solid-color PNG."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = np.full((*size, 3), color, dtype=np.uint8)
    cv2.imwrite(path, img)


def _ns(**kwargs):
    """Build an argparse.Namespace with sensible defaults."""
    defaults = dict(
        gt='', restored='', crop_border=0, suffix='',
        test_y_channel=False, correct_mean_var=False)
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


# ===================================================================
# Group A — strip_suffix
# ===================================================================

class TestStripSuffix:

    def test_basic_strip(self):
        assert cps.strip_suffix('img001_x4.png', '_x4') == 'img001.png'

    def test_no_match_returns_none(self):
        assert cps.strip_suffix('img001.png', '_x4') is None

    def test_different_extension(self):
        assert cps.strip_suffix('photo_x4.jpg', '_x4') == 'photo.jpg'

    def test_empty_suffix_returns_none(self):
        assert cps.strip_suffix('img.png', '') is None

    def test_suffix_in_middle(self):
        # suffix must be at end of stem
        assert cps.strip_suffix('img_x4_extra.png', '_x4') is None


# ===================================================================
# Group B — match_images (no suffix)
# ===================================================================

class TestMatchImagesNoSuffix:

    def test_exact_match(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        for name in ('a.png', 'b.png'):
            _write_img(str(gt / name))
            _write_img(str(rs / name))
        pairs = cps.match_images(str(gt), str(rs))
        assert len(pairs) == 2

    def test_missing_restored(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'a.png'))
        _write_img(str(gt / 'b.png'))
        _write_img(str(rs / 'a.png'))
        with pytest.raises(ValueError, match='no counterpart'):
            cps.match_images(str(gt), str(rs))

    def test_extra_restored(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'a.png'))
        _write_img(str(rs / 'a.png'))
        _write_img(str(rs / 'extra.png'))
        with pytest.raises(ValueError, match='no GT counterpart'):
            cps.match_images(str(gt), str(rs))

    def test_subdirectory(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        for name in ('sub/img.png', 'img2.png'):
            _write_img(str(gt / name))
            _write_img(str(rs / name))
        pairs = cps.match_images(str(gt), str(rs))
        rel = [os.path.relpath(p[0], str(gt)) for p in pairs]
        assert 'sub/img.png' in rel
        assert 'img2.png' in rel

    def test_subdir_mismatch(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'sub/img.png'))
        _write_img(str(rs / 'img.png'))  # wrong location
        with pytest.raises(ValueError):
            cps.match_images(str(gt), str(rs))

    def test_empty_gt_dir(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        gt.mkdir()
        _write_img(str(rs / 'a.png'))
        with pytest.raises(ValueError, match='No images found in GT'):
            cps.match_images(str(gt), str(rs))

    def test_empty_restored_dir(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        rs.mkdir()
        _write_img(str(gt / 'a.png'))
        with pytest.raises(ValueError, match='No images found in restored'):
            cps.match_images(str(gt), str(rs))


# ===================================================================
# Group C — match_images (with suffix)
# ===================================================================

class TestMatchImagesWithSuffix:

    def test_basic_suffix_match(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'img001.png'))
        _write_img(str(rs / 'img001_x4.png'))
        pairs = cps.match_images(str(gt), str(rs), suffix='_x4')
        assert len(pairs) == 1

    def test_suffix_missing_in_restored(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'img001.png'))
        _write_img(str(rs / 'img001.png'))  # no _x4
        with pytest.raises(ValueError, match='do not contain suffix'):
            cps.match_images(str(gt), str(rs), suffix='_x4')

    def test_extra_restored_with_suffix(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'img001.png'))
        _write_img(str(rs / 'img001_x4.png'))
        _write_img(str(rs / 'img999_x4.png'))  # no GT
        with pytest.raises(ValueError, match='do not exist'):
            cps.match_images(str(gt), str(rs), suffix='_x4')

    def test_missing_gt_with_suffix(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'img001.png'))
        _write_img(str(gt / 'img002.png'))
        _write_img(str(rs / 'img001_x4.png'))
        # img002 has no restored counterpart
        with pytest.raises(ValueError, match='no counterpart'):
            cps.match_images(str(gt), str(rs), suffix='_x4')

    def test_subdirectory_with_suffix(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'sub/img.png'))
        _write_img(str(rs / 'sub/img_x4.png'))
        pairs = cps.match_images(str(gt), str(rs), suffix='_x4')
        assert len(pairs) == 1
        assert 'sub' in pairs[0][0]

    def test_mixed_extensions_reported(self, tmp_path):
        """Restored files with different extensions than GT are flagged."""
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'img.png'))
        _write_img(str(rs / 'img_x4.jpg'))  # strips to img.jpg, not in GT (GT has img.png)
        with pytest.raises(ValueError, match='do not exist'):
            cps.match_images(str(gt), str(rs), suffix='_x4')

    def test_restored_no_gt_match(self, tmp_path):
        """Restored file that strips correctly but GT doesn't exist."""
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'img.png'))
        _write_img(str(rs / 'img_x4.png'))
        _write_img(str(rs / 'ghost_x4.png'))  # strips to ghost.png, not in GT
        with pytest.raises(ValueError, match='do not exist'):
            cps.match_images(str(gt), str(rs), suffix='_x4')


# ===================================================================
# Group D — correct_mean_var
# ===================================================================

class TestCorrectMeanVar:

    def test_identical_images(self):
        img = np.random.rand(16, 16, 3).astype(np.float32)
        out = cps.correct_mean_var(img, img.copy())
        np.testing.assert_allclose(out, img, atol=1e-5)

    def test_shifted_mean(self):
        img_gt = np.random.rand(16, 16, 3).astype(np.float32)
        img_rs = img_gt + 0.1  # shift mean up
        out = cps.correct_mean_var(img_gt, img_rs)
        # mean should be closer to GT after correction
        for j in range(3):
            np.testing.assert_allclose(np.mean(out[:, :, j]),
                                       np.mean(img_gt[:, :, j]), atol=1e-4)

    def test_grayscale_raises(self):
        img = np.random.rand(16, 16).astype(np.float32)
        with pytest.raises(ValueError, match='3-channel'):
            cps.correct_mean_var(img, img)


# ===================================================================
# Group E — calculate_metrics_for_pair
# ===================================================================

class TestCalculateMetricsForPair:

    def test_identical_images(self, tmp_path):
        gt_p = str(tmp_path / 'gt.png')
        rs_p = str(tmp_path / 'rs.png')
        _write_img(gt_p, color=(100, 150, 200))
        _write_img(rs_p, color=(100, 150, 200))
        psnr, ssim = cps.calculate_metrics_for_pair(gt_p, rs_p)
        assert psnr == float('inf')
        assert ssim == pytest.approx(1.0, abs=1e-6)

    def test_corrupt_file(self, tmp_path):
        gt_p = str(tmp_path / 'gt.png')
        rs_p = str(tmp_path / 'rs.png')
        _write_img(gt_p)
        # write garbage
        with open(rs_p, 'w') as f:
            f.write('not an image')
        with pytest.raises(ValueError, match='Cannot read restored'):
            cps.calculate_metrics_for_pair(gt_p, rs_p)

    def test_shape_mismatch(self, tmp_path):
        gt_p = str(tmp_path / 'gt.png')
        rs_p = str(tmp_path / 'rs.png')
        _write_img(gt_p, size=(16, 16))
        _write_img(rs_p, size=(20, 20))
        with pytest.raises(ValueError, match='Shape mismatch'):
            cps.calculate_metrics_for_pair(gt_p, rs_p)

    def test_y_channel(self, tmp_path):
        gt_p = str(tmp_path / 'gt.png')
        rs_p = str(tmp_path / 'rs.png')
        _write_img(gt_p, color=(100, 150, 200))
        _write_img(rs_p, color=(105, 148, 202))
        psnr, ssim = cps.calculate_metrics_for_pair(gt_p, rs_p, test_y_channel=True)
        assert isinstance(psnr, float)
        assert isinstance(ssim, float)

    def test_crop_border(self, tmp_path):
        gt_p = str(tmp_path / 'gt.png')
        rs_p = str(tmp_path / 'rs.png')
        _write_img(gt_p, size=(20, 20))
        _write_img(rs_p, size=(20, 20))
        psnr, ssim = cps.calculate_metrics_for_pair(gt_p, rs_p, crop_border=2)
        assert psnr == float('inf')
        assert ssim == pytest.approx(1.0, abs=1e-6)


# ===================================================================
# Group F — end-to-end main()
# ===================================================================

class TestMain:

    def test_matching_dirs(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        for i in range(3):
            _write_img(str(gt / f'img{i:03d}.png'), color=(100 + i * 10, 100, 100))
            _write_img(str(rs / f'img{i:03d}.png'), color=(100 + i * 10, 100, 100))
        args = _ns(gt=str(gt), restored=str(rs))
        psnr_list, ssim_list = cps.main(args)
        assert len(psnr_list) == 3
        assert len(ssim_list) == 3
        # identical images → all inf
        assert all(p == float('inf') for p in psnr_list)

    def test_correct_mean_var_flag(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'a.png'), color=(100, 120, 140))
        _write_img(str(rs / 'a.png'), color=(110, 125, 135))
        args = _ns(gt=str(gt), restored=str(rs), correct_mean_var=True)
        psnr_list, ssim_list = cps.main(args)
        assert len(psnr_list) == 1
        assert isinstance(psnr_list[0], float)

    def test_mismatched_dirs(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'a.png'))
        _write_img(str(gt / 'b.png'))
        _write_img(str(rs / 'a.png'))
        args = _ns(gt=str(gt), restored=str(rs))
        with pytest.raises(ValueError, match='no counterpart'):
            cps.main(args)

    def test_with_suffix(self, tmp_path):
        gt = tmp_path / 'gt'
        rs = tmp_path / 'restored'
        _write_img(str(gt / 'img.png'), color=(80, 90, 100))
        _write_img(str(rs / 'img_SRx4.png'), color=(80, 90, 100))
        args = _ns(gt=str(gt), restored=str(rs), suffix='_SRx4')
        psnr_list, _ = cps.main(args)
        assert len(psnr_list) == 1
        assert psnr_list[0] == float('inf')
