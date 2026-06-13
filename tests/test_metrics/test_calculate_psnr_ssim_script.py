import argparse
import importlib.util
import os
import cv2
import numpy as np
import pytest
from os import path as osp

# ``scripts`` is not an importable package, so load the script directly by path.
_SCRIPT_PATH = osp.abspath(
    osp.join(osp.dirname(__file__), os.pardir, os.pardir, 'scripts', 'metrics', 'calculate_psnr_ssim.py'))
_spec = importlib.util.spec_from_file_location('calculate_psnr_ssim_script', _SCRIPT_PATH)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)


def _write_image(path, value=64, size=(24, 24, 3)):
    """Write a tiny constant image, creating parent folders as needed."""
    os.makedirs(osp.dirname(path), exist_ok=True)
    cv2.imwrite(path, np.full(size, value, dtype=np.uint8))


def test_match_relpath_respects_subfolders(tmp_path):
    """relpath mode pairs images that share the same path relative to each folder."""
    gt = str(tmp_path / 'gt')
    restored = str(tmp_path / 'restored')
    for rel in ['a/0001.png', 'b/0002.png', '0003.png']:
        _write_image(osp.join(gt, rel))
        _write_image(osp.join(restored, rel))

    pairs = script.get_paired_paths(gt, restored, match='relpath')

    assert [key for key, _, _ in pairs] == ['0003.png', 'a/0001.png', 'b/0002.png']
    for key, gt_path, restored_path in pairs:
        assert osp.exists(gt_path) and osp.exists(restored_path)
        assert osp.relpath(gt_path, gt).replace('\\', '/') == key
        assert osp.relpath(restored_path, restored).replace('\\', '/') == key


def test_match_name_ignores_folders(tmp_path):
    """name mode pairs by file name even when the folder layouts differ."""
    gt = str(tmp_path / 'gt')
    restored = str(tmp_path / 'restored')
    _write_image(osp.join(gt, 'sub1', 'cat.png'))
    _write_image(osp.join(restored, 'sub2', 'cat.png'))

    # relpath mode cannot pair them: the relative paths differ.
    with pytest.raises(ValueError):
        script.get_paired_paths(gt, restored, match='relpath')

    pairs = script.get_paired_paths(gt, restored, match='name')
    assert [key for key, _, _ in pairs] == ['cat.png']


def test_missing_restored_raises(tmp_path):
    """A GT image without a restored counterpart is reported clearly."""
    gt = str(tmp_path / 'gt')
    restored = str(tmp_path / 'restored')
    _write_image(osp.join(gt, '0001.png'))
    _write_image(osp.join(gt, '0002.png'))
    _write_image(osp.join(restored, '0001.png'))

    with pytest.raises(ValueError) as err:
        script.get_paired_paths(gt, restored)
    message = str(err.value)
    assert 'Missing' in message
    assert '0002.png' in message


def test_extra_restored_raises(tmp_path):
    """A restored image without a GT counterpart is reported clearly."""
    gt = str(tmp_path / 'gt')
    restored = str(tmp_path / 'restored')
    _write_image(osp.join(gt, '0001.png'))
    _write_image(osp.join(restored, '0001.png'))
    _write_image(osp.join(restored, 'extra.png'))

    with pytest.raises(ValueError) as err:
        script.get_paired_paths(gt, restored)
    message = str(err.value)
    assert 'Extra' in message
    assert 'extra.png' in message


def test_duplicate_match_raises(tmp_path):
    """Two images collapsing to one key (name mode) is reported as a duplicate."""
    gt = str(tmp_path / 'gt')
    restored = str(tmp_path / 'restored')
    _write_image(osp.join(gt, 'a', 'img.png'))
    _write_image(osp.join(gt, 'b', 'img.png'))
    _write_image(osp.join(restored, 'a', 'img.png'))
    _write_image(osp.join(restored, 'b', 'img.png'))

    with pytest.raises(ValueError) as err:
        script.get_paired_paths(gt, restored, match='name')
    assert 'Duplicate' in str(err.value)

    # relpath mode keeps them distinct and pairs cleanly.
    pairs = script.get_paired_paths(gt, restored, match='relpath')
    assert sorted(key for key, _, _ in pairs) == ['a/img.png', 'b/img.png']


def test_suffix_matching(tmp_path):
    """A trailing suffix on restored file names is stripped before matching."""
    gt = str(tmp_path / 'gt')
    restored = str(tmp_path / 'restored')
    _write_image(osp.join(gt, '0001.png'))
    _write_image(osp.join(gt, '0002.png'))
    _write_image(osp.join(restored, '0001_out.png'))
    _write_image(osp.join(restored, '0002_out.png'))

    # Without the suffix, the names do not line up.
    with pytest.raises(ValueError):
        script.get_paired_paths(gt, restored)

    pairs = script.get_paired_paths(gt, restored, suffix='_out')
    assert [key for key, _, _ in pairs] == ['0001.png', '0002.png']
    assert all('_out' in restored_path for _, _, restored_path in pairs)


def test_empty_folders_raises(tmp_path):
    """Empty folders produce a clear 'no images' error rather than a divide-by-zero."""
    gt = str(tmp_path / 'gt')
    restored = str(tmp_path / 'restored')
    os.makedirs(gt)
    os.makedirs(restored)
    with pytest.raises(ValueError) as err:
        script.get_paired_paths(gt, restored)
    assert 'No images' in str(err.value)


def test_invalid_match_raises(tmp_path):
    """An unsupported match mode is rejected up front."""
    with pytest.raises(ValueError):
        script.get_paired_paths(str(tmp_path), str(tmp_path), match='bogus')


def test_main_end_to_end(tmp_path):
    """main() pairs a small nested set and computes metrics (identical -> PSNR inf)."""
    gt = str(tmp_path / 'gt')
    restored = str(tmp_path / 'restored')
    for rel, value in [('a/0001.png', 50), ('0002.png', 200)]:
        _write_image(osp.join(gt, rel), value=value)
        _write_image(osp.join(restored, rel), value=value)

    args = argparse.Namespace(
        gt=gt, restored=restored, crop_border=0, suffix='', match='relpath', test_y_channel=False,
        correct_mean_var=False)
    result = script.main(args)

    assert result['num_pairs'] == 2
    assert result['psnr'] == float('inf')
    assert result['ssim'] == pytest.approx(1.0)


def test_main_y_channel_with_crop(tmp_path):
    """The Y-channel + crop_border path still runs end-to-end after the refactor."""
    gt = str(tmp_path / 'gt')
    restored = str(tmp_path / 'restored')
    _write_image(osp.join(gt, '0001.png'), value=80)
    _write_image(osp.join(restored, '0001.png'), value=90)

    args = argparse.Namespace(
        gt=gt, restored=restored, crop_border=2, suffix='', match='relpath', test_y_channel=True,
        correct_mean_var=False)
    result = script.main(args)

    assert result['num_pairs'] == 1
    assert np.isfinite(result['psnr'])
    assert 0.0 <= result['ssim'] <= 1.0
