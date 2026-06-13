import cv2
import numpy as np
import os
import pytest

from basicsr.data.data_util import verify_paired_dataset
from basicsr.data.paired_image_dataset import PairedImageDataset


def _make_img(path, h, w, c=3):
    """Write a random colour image to *path* and return the path."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = np.random.randint(0, 255, (h, w, c), dtype=np.uint8)
    cv2.imwrite(path, img)
    return path


@pytest.fixture()
def paired_dirs(tmp_path):
    """Create a small clean LQ/GT dataset on disk (scale=4)."""
    gt_dir = str(tmp_path / 'gt')
    lq_dir = str(tmp_path / 'lq')
    os.makedirs(gt_dir, exist_ok=True)
    os.makedirs(lq_dir, exist_ok=True)

    for name, (gh, gw) in [('a.png', (128, 128)), ('b.png', (64, 96))]:
        _make_img(os.path.join(gt_dir, name), gh, gw)
        _make_img(os.path.join(lq_dir, name), gh // 4, gw // 4)

    return lq_dir, gt_dir


# ------------------------------------------------------------------ #
#  Unit tests for verify_paired_dataset                              #
# ------------------------------------------------------------------ #
class TestVerifyPairedDataset:

    def _disk_backend(self):
        return {'type': 'disk'}

    def test_clean_dataset_passes(self, paired_dirs):
        """No errors should be raised for a valid dataset."""
        lq_dir, gt_dir = paired_dirs
        paths = [
            {'lq_path': os.path.join(lq_dir, 'a.png'),
             'gt_path': os.path.join(gt_dir, 'a.png')},
            {'lq_path': os.path.join(lq_dir, 'b.png'),
             'gt_path': os.path.join(gt_dir, 'b.png')},
        ]
        # should not raise
        verify_paired_dataset(paths, self._disk_backend(), scale=4)

    def test_missing_lq_detected(self, paired_dirs):
        lq_dir, gt_dir = paired_dirs
        paths = [
            {'lq_path': os.path.join(lq_dir, 'MISSING.png'),
             'gt_path': os.path.join(gt_dir, 'a.png')},
        ]
        with pytest.raises(RuntimeError, match=r'\[MISSING\].*lq_path'):
            verify_paired_dataset(paths, self._disk_backend(), scale=4)

    def test_missing_gt_detected(self, paired_dirs):
        lq_dir, gt_dir = paired_dirs
        paths = [
            {'lq_path': os.path.join(lq_dir, 'a.png'),
             'gt_path': os.path.join(gt_dir, 'MISSING.png')},
        ]
        with pytest.raises(RuntimeError, match=r'\[MISSING\].*gt_path'):
            verify_paired_dataset(paths, self._disk_backend(), scale=4)

    def test_unreadable_image_detected(self, paired_dirs):
        lq_dir, gt_dir = paired_dirs
        # write garbage bytes where a valid image should be
        corrupt_path = os.path.join(gt_dir, 'corrupt.png')
        with open(corrupt_path, 'wb') as f:
            f.write(b'\x00\x01\x02NOT_AN_IMAGE')

        paths = [
            {'lq_path': os.path.join(lq_dir, 'a.png'),
             'gt_path': corrupt_path},
        ]
        with pytest.raises(RuntimeError, match=r'\[UNREADABLE\]'):
            verify_paired_dataset(paths, self._disk_backend(), scale=4)

    def test_size_mismatch_detected(self, tmp_path):
        gt_dir = str(tmp_path / 'gt')
        lq_dir = str(tmp_path / 'lq')

        # LQ 32x32, GT should be 128x128 for scale=4, but we make it 100x100
        _make_img(os.path.join(gt_dir, 'bad.png'), 100, 100)
        _make_img(os.path.join(lq_dir, 'bad.png'), 32, 32)

        paths = [
            {'lq_path': os.path.join(lq_dir, 'bad.png'),
             'gt_path': os.path.join(gt_dir, 'bad.png')},
        ]
        with pytest.raises(RuntimeError, match=r'\[SIZE_MISMATCH\].*expected gt=\(128,128\)'):
            verify_paired_dataset(paths, self._disk_backend(), scale=4)

    def test_multiple_errors_collected(self, tmp_path):
        """All errors should appear in one report, not fail on the first."""
        gt_dir = str(tmp_path / 'gt')
        lq_dir = str(tmp_path / 'lq')

        # sample 0: clean
        _make_img(os.path.join(gt_dir, 'ok.png'), 128, 128)
        _make_img(os.path.join(lq_dir, 'ok.png'), 32, 32)

        # sample 1: missing GT
        _make_img(os.path.join(lq_dir, 'miss.png'), 32, 32)

        # sample 2: size mismatch
        _make_img(os.path.join(gt_dir, 'bad.png'), 100, 100)
        _make_img(os.path.join(lq_dir, 'bad.png'), 32, 32)

        paths = [
            {'lq_path': os.path.join(lq_dir, 'ok.png'),
             'gt_path': os.path.join(gt_dir, 'ok.png')},
            {'lq_path': os.path.join(lq_dir, 'miss.png'),
             'gt_path': os.path.join(gt_dir, 'miss.png')},
            {'lq_path': os.path.join(lq_dir, 'bad.png'),
             'gt_path': os.path.join(gt_dir, 'bad.png')},
        ]
        with pytest.raises(RuntimeError) as exc_info:
            verify_paired_dataset(paths, self._disk_backend(), scale=4)

        msg = str(exc_info.value)
        assert '2 error(s) in 3 samples' in msg
        assert '[MISSING]' in msg
        assert '[SIZE_MISMATCH]' in msg
        assert 'Index 1' in msg
        assert 'Index 2' in msg


# ------------------------------------------------------------------ #
#  Integration test: PairedImageDataset with verify=True             #
# ------------------------------------------------------------------ #
class TestPairedImageDatasetVerify:

    def test_verify_true_catches_errors(self, tmp_path):
        """PairedImageDataset(verify=True) should raise on bad data."""
        gt_dir = str(tmp_path / 'gt')
        lq_dir = str(tmp_path / 'lq')

        _make_img(os.path.join(gt_dir, 'good.png'), 128, 128)
        _make_img(os.path.join(lq_dir, 'good.png'), 32, 32)
        # corrupt GT
        with open(os.path.join(gt_dir, 'bad.png'), 'wb') as f:
            f.write(b'\x00garbage')
        _make_img(os.path.join(lq_dir, 'bad.png'), 32, 32)

        opt = dict(
            name='Test',
            type='PairedImageDataset',
            dataroot_gt=gt_dir,
            dataroot_lq=lq_dir,
            io_backend={'type': 'disk'},
            scale=4,
            gt_size=128,
            use_hflip=False,
            use_rot=False,
            phase='train',
            verify=True,
        )
        with pytest.raises(RuntimeError, match=r'\[UNREADABLE\]'):
            PairedImageDataset(opt)

    def test_verify_default_off(self, tmp_path):
        """Without verify=True the dataset should build even with bad data."""
        gt_dir = str(tmp_path / 'gt')
        lq_dir = str(tmp_path / 'lq')

        _make_img(os.path.join(gt_dir, 'a.png'), 128, 128)
        _make_img(os.path.join(lq_dir, 'a.png'), 32, 32)
        # corrupt GT — would fail verify, but verify is off by default
        with open(os.path.join(gt_dir, 'b.png'), 'wb') as f:
            f.write(b'\x00garbage')
        _make_img(os.path.join(lq_dir, 'b.png'), 32, 32)

        opt = dict(
            name='Test',
            type='PairedImageDataset',
            dataroot_gt=gt_dir,
            dataroot_lq=lq_dir,
            io_backend={'type': 'disk'},
            scale=4,
            gt_size=128,
            use_hflip=False,
            use_rot=False,
            phase='train',
            # verify is NOT set → default off
        )
        dataset = PairedImageDataset(opt)
        assert len(dataset) == 2  # built fine despite corrupt file
