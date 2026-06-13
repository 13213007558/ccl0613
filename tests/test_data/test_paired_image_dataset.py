import cv2
import numpy as np
import pytest
import yaml

from basicsr.data.paired_image_dataset import PairedImageDataset


def _write_img(path, h, w):
    cv2.imwrite(str(path), np.zeros((h, w, 3), dtype=np.uint8))


def test_pairedimagedataset():
    """Test dataset: PairedImageDataset"""

    opt_str = r"""
name: Test
type: PairedImageDataset
dataroot_gt: tests/data/gt
dataroot_lq: tests/data/lq
meta_info_file: tests/data/meta_info_gt.txt
filename_tmpl: '{}'
io_backend:
    type: disk

scale: 4
mean: [0.5, 0.5, 0.5]
std: [0.5, 0.5, 0.5]
gt_size: 128
use_hflip: true
use_rot: true

phase: train
"""
    opt = yaml.safe_load(opt_str)

    dataset = PairedImageDataset(opt)
    assert dataset.io_backend_opt['type'] == 'disk'  # io backend
    assert len(dataset) == 2  # whether to read correct meta info
    assert dataset.mean == [0.5, 0.5, 0.5]

    # test __getitem__
    result = dataset.__getitem__(0)
    # check returned keys
    expected_keys = ['lq', 'gt', 'lq_path', 'gt_path']
    assert set(expected_keys).issubset(set(result.keys()))
    # check shape and contents
    assert result['gt'].shape == (3, 128, 128)
    assert result['lq'].shape == (3, 32, 32)
    assert result['lq_path'] == 'tests/data/lq/baboon.png'
    assert result['gt_path'] == 'tests/data/gt/baboon.png'

    # ------------------ test filename_tmpl -------------------- #
    opt.pop('filename_tmpl')
    opt['io_backend'] = dict(type='disk')
    dataset = PairedImageDataset(opt)
    assert dataset.filename_tmpl == '{}'

    # ------------------ test scan folder mode -------------------- #
    opt.pop('meta_info_file')
    opt['io_backend'] = dict(type='disk')
    dataset = PairedImageDataset(opt)
    assert dataset.io_backend_opt['type'] == 'disk'  # io backend
    assert len(dataset) == 2  # whether to correctly scan folders

    # ------------------ test lmdb backend and with y channel-------------------- #
    opt['dataroot_gt'] = 'tests/data/gt.lmdb'
    opt['dataroot_lq'] = 'tests/data/lq.lmdb'
    opt['io_backend'] = dict(type='lmdb')
    opt['color'] = 'y'
    opt['mean'] = [0.5]
    opt['std'] = [0.5]

    dataset = PairedImageDataset(opt)
    assert dataset.io_backend_opt['type'] == 'lmdb'  # io backend
    assert len(dataset) == 2  # whether to read correct meta info
    assert dataset.std == [0.5]

    # test __getitem__
    result = dataset.__getitem__(1)
    # check returned keys
    expected_keys = ['lq', 'gt', 'lq_path', 'gt_path']
    assert set(expected_keys).issubset(set(result.keys()))
    # check shape and contents
    assert result['gt'].shape == (1, 128, 128)
    assert result['lq'].shape == (1, 32, 32)
    assert result['lq_path'] == 'comic'
    assert result['gt_path'] == 'comic'

    # ------------------ test case: val/test mode -------------------- #
    opt['phase'] = 'test'
    opt['io_backend'] = dict(type='lmdb')
    dataset = PairedImageDataset(opt)

    # test __getitem__
    result = dataset.__getitem__(0)
    # check returned keys
    expected_keys = ['lq', 'gt', 'lq_path', 'gt_path']
    assert set(expected_keys).issubset(set(result.keys()))
    # check shape and contents
    assert result['gt'].shape == (1, 480, 492)
    assert result['lq'].shape == (1, 120, 123)
    assert result['lq_path'] == 'baboon'
    assert result['gt_path'] == 'baboon'


def test_pairedimagedataset_precheck_pass(tmp_path):
    """precheck should not raise when every pair is consistent."""
    gt_dir, lq_dir = tmp_path / 'gt', tmp_path / 'lq'
    gt_dir.mkdir()
    lq_dir.mkdir()
    _write_img(gt_dir / 'img1.png', 128, 128)
    _write_img(lq_dir / 'img1.png', 32, 32)

    opt = dict(
        name='Test',
        type='PairedImageDataset',
        dataroot_gt=str(gt_dir),
        dataroot_lq=str(lq_dir),
        io_backend=dict(type='disk'),
        scale=4,
        gt_size=64,
        use_hflip=False,
        use_rot=False,
        phase='train',
        precheck=True)

    dataset = PairedImageDataset(opt)
    assert len(dataset) == 1


def test_pairedimagedataset_precheck_detects_problems(tmp_path):
    """precheck should report missing files and size/scale mismatches per sample."""
    gt_dir, lq_dir = tmp_path / 'gt', tmp_path / 'lq'
    gt_dir.mkdir()
    lq_dir.mkdir()
    # index 0: good pair
    _write_img(gt_dir / 'good.png', 128, 128)
    _write_img(lq_dir / 'good.png', 32, 32)
    # index 1: size/scale mismatch (40 * 4 = 160 != 128)
    _write_img(gt_dir / 'badsize.png', 128, 128)
    _write_img(lq_dir / 'badsize.png', 40, 40)
    # index 2: missing LQ file (only GT exists)
    _write_img(gt_dir / 'nolq.png', 128, 128)

    meta = tmp_path / 'meta.txt'
    meta.write_text('good.png\nbadsize.png\nnolq.png\n')

    opt = dict(
        name='Test',
        type='PairedImageDataset',
        dataroot_gt=str(gt_dir),
        dataroot_lq=str(lq_dir),
        meta_info_file=str(meta),
        filename_tmpl='{}',
        io_backend=dict(type='disk'),
        scale=4,
        gt_size=64,
        use_hflip=False,
        use_rot=False,
        phase='train',
        precheck=True)

    with pytest.raises(ValueError) as exc_info:
        PairedImageDataset(opt)

    msg = str(exc_info.value)
    # the good pair must not be reported, the two broken samples must be, with localization
    assert 'good.png' not in msg
    assert '[index 1]' in msg and 'size/scale mismatch' in msg and 'badsize.png' in msg
    assert '[index 2]' in msg and 'missing LQ file' in msg and 'nolq.png' in msg


def test_pairedimagedataset_precheck_off_by_default(tmp_path):
    """Without the precheck flag, a size mismatch must not be inspected or raised."""
    gt_dir, lq_dir = tmp_path / 'gt', tmp_path / 'lq'
    gt_dir.mkdir()
    lq_dir.mkdir()
    _write_img(gt_dir / 'img1.png', 128, 128)
    _write_img(lq_dir / 'img1.png', 40, 40)  # wrong ratio, but precheck is off

    opt = dict(
        name='Test',
        type='PairedImageDataset',
        dataroot_gt=str(gt_dir),
        dataroot_lq=str(lq_dir),
        io_backend=dict(type='disk'),
        scale=4,
        gt_size=64,
        use_hflip=False,
        use_rot=False,
        phase='train')

    dataset = PairedImageDataset(opt)  # must construct without raising
    assert len(dataset) == 1
