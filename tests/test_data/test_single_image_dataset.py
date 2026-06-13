import cv2
import numpy as np
import os
import yaml

from basicsr.data.single_image_dataset import SingleImageDataset


def test_singleimagedataset():
    """Test dataset: SingleImageDataset"""

    opt_str = r"""
name: Test
type: SingleImageDataset
dataroot_lq: tests/data/lq
meta_info_file: tests/data/meta_info_gt.txt
io_backend:
    type: disk

mean: [0.5, 0.5, 0.5]
std: [0.5, 0.5, 0.5]
"""
    opt = yaml.safe_load(opt_str)

    dataset = SingleImageDataset(opt)
    assert dataset.io_backend_opt['type'] == 'disk'  # io backend
    assert len(dataset) == 2  # whether to read correct meta info
    assert dataset.mean == [0.5, 0.5, 0.5]

    # test __getitem__
    result = dataset.__getitem__(0)
    # check returned keys
    expected_keys = ['lq', 'lq_path']
    assert set(expected_keys).issubset(set(result.keys()))
    # check shape and contents
    assert result['lq'].shape == (3, 120, 123)
    assert result['lq_path'] == 'tests/data/lq/baboon.png'

    # ------------------ test scan folder mode -------------------- #
    opt.pop('meta_info_file')
    opt['io_backend'] = dict(type='disk')
    dataset = SingleImageDataset(opt)
    assert dataset.io_backend_opt['type'] == 'disk'  # io backend
    assert len(dataset) == 2  # whether to correctly scan folders

    # ------------------ test lmdb backend and with y channel-------------------- #
    opt['dataroot_lq'] = 'tests/data/lq.lmdb'
    opt['io_backend'] = dict(type='lmdb')
    opt['color'] = 'y'
    opt['mean'] = [0.5]
    opt['std'] = [0.5]

    dataset = SingleImageDataset(opt)
    assert dataset.io_backend_opt['type'] == 'lmdb'  # io backend
    assert len(dataset) == 2  # whether to read correct meta info
    assert dataset.std == [0.5]

    # test __getitem__
    result = dataset.__getitem__(1)
    # check returned keys
    expected_keys = ['lq', 'lq_path']
    assert set(expected_keys).issubset(set(result.keys()))
    # check shape and contents
    assert result['lq'].shape == (1, 90, 60)
    assert result['lq_path'] == 'comic'


def _write_tiny_png(path):
    """Create a minimal valid 4x4 RGB PNG at *path*."""
    img = np.random.randint(0, 255, (4, 4, 3), dtype=np.uint8)
    cv2.imwrite(path, img)


def test_singleimagedataset_recursive_and_suffix(tmp_path):
    """recursive=True + img_suffix should find only matching files in all sub-dirs."""
    # Build directory tree:
    #   tmp_path/
    #   ├── a.png
    #   ├── notes.txt
    #   └── sub/
    #       ├── b.png
    #       └── config.json
    _write_tiny_png(str(tmp_path / 'a.png'))
    (tmp_path / 'notes.txt').write_text('hello')
    sub = tmp_path / 'sub'
    sub.mkdir()
    _write_tiny_png(str(sub / 'b.png'))
    (sub / 'config.json').write_text('{}')

    opt = {
        'name': 'TestRecursive',
        'type': 'SingleImageDataset',
        'dataroot_lq': str(tmp_path),
        'io_backend': {'type': 'disk'},
        'recursive': True,
        'img_suffix': ('.png',),
    }
    dataset = SingleImageDataset(opt)

    # Should find exactly the two .png files, skipping .txt and .json
    assert len(dataset) == 2
    basenames = sorted(os.path.basename(p) for p in dataset.paths)
    assert basenames == ['a.png', 'b.png']

    # __getitem__ should successfully load the image
    result = dataset[0]
    assert result['lq'].shape == (3, 4, 4)
    assert result['lq_path'].endswith('.png')


def test_singleimagedataset_default_no_filter_no_recurse(tmp_path):
    """Without recursive / img_suffix the behaviour must stay identical to the old code."""
    # Same tree as above
    _write_tiny_png(str(tmp_path / 'a.png'))
    (tmp_path / 'notes.txt').write_text('hello')
    sub = tmp_path / 'sub'
    sub.mkdir()
    _write_tiny_png(str(sub / 'b.png'))
    (sub / 'config.json').write_text('{}')

    opt = {
        'name': 'TestDefault',
        'type': 'SingleImageDataset',
        'dataroot_lq': str(tmp_path),
        'io_backend': {'type': 'disk'},
    }
    dataset = SingleImageDataset(opt)

    # No recursion → only top-level files; no suffix filter → both .png and .txt
    assert len(dataset) == 2
    basenames = sorted(os.path.basename(p) for p in dataset.paths)
    assert basenames == ['a.png', 'notes.txt']
