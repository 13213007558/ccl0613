import cv2
import numpy as np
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


def test_singleimagedataset_recursive_and_suffix(tmp_path):
    """Folder mode: default-off recursive scan and image-suffix filtering.

    Builds a messy lq folder (nested subdirs plus txt/json files) and checks
    that the new ``recursive`` and ``image_suffix`` options behave correctly
    while leaving the default behavior unchanged.
    """

    def write_img(path):
        cv2.imwrite(str(path), np.random.randint(0, 256, (8, 8, 3), dtype=np.uint8))

    # tmp_path/
    #   a.png  b.jpg  notes.txt  meta.json
    #   sub/c.png  sub/d.txt
    #   sub/deep/e.png
    write_img(tmp_path / 'a.png')
    write_img(tmp_path / 'b.jpg')
    (tmp_path / 'notes.txt').write_text('not an image')
    (tmp_path / 'meta.json').write_text('{"k": 1}')
    sub = tmp_path / 'sub'
    sub.mkdir()
    write_img(sub / 'c.png')
    (sub / 'd.txt').write_text('nope')
    deep = sub / 'deep'
    deep.mkdir()
    write_img(deep / 'e.png')

    def make_opt(**extra):
        opt = {
            'name': 'Test',
            'type': 'SingleImageDataset',
            'dataroot_lq': str(tmp_path),
            'io_backend': {'type': 'disk'},
        }
        opt.update(extra)
        return opt

    # default: backward compatible -> non-recursive, no filter (txt/json included)
    assert len(SingleImageDataset(make_opt())) == 4
    # suffix filter only (non-recursive): drops txt/json
    assert len(SingleImageDataset(make_opt(image_suffix=['.png', '.jpg']))) == 2
    # recursive only: every file in the tree, including txt/json
    assert len(SingleImageDataset(make_opt(recursive=True))) == 7
    # single-string suffix is also accepted
    assert len(SingleImageDataset(make_opt(recursive=True, image_suffix='.png'))) == 3
    # recursive + suffix: only images, across all subdirs (the real-world case)
    dataset = SingleImageDataset(make_opt(recursive=True, image_suffix=['.png', '.jpg']))
    assert len(dataset) == 4

    # __getitem__ still returns a valid lq tensor and path
    result = dataset.__getitem__(0)
    assert set(['lq', 'lq_path']).issubset(set(result.keys()))
    assert result['lq'].shape == (3, 8, 8)
    assert result['lq_path'].endswith(('.png', '.jpg'))
