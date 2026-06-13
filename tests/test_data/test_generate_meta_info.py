import importlib.util
import sys
from os import path as osp

import pytest
from PIL import Image

# ``scripts`` is not an importable package, so load the standalone script by path.
_SCRIPT_PATH = osp.join(
    osp.dirname(osp.dirname(osp.dirname(osp.abspath(__file__)))),
    'scripts', 'data_preparation', 'generate_meta_info.py')
_spec = importlib.util.spec_from_file_location('generate_meta_info', _SCRIPT_PATH)
generate_meta_info_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(generate_meta_info_module)
generate_meta_info = generate_meta_info_module.generate_meta_info


def test_generate_meta_info(tmp_path):
    """Core behaviour: any image folder -> sorted `name (h,w,c)` lines."""
    img_dir = tmp_path / 'images'
    img_dir.mkdir()
    # PIL size is (width, height); meta info records (height, width, n_channel).
    Image.new('RGB', (20, 10)).save(img_dir / 'b.png')  # -> b.png (10,20,3)
    Image.new('L', (5, 7)).save(img_dir / 'a.png')  # -> a.png (7,5,1)

    meta_info_path = tmp_path / 'meta.txt'
    generate_meta_info(str(img_dir), str(meta_info_path), suffix='png')

    lines = meta_info_path.read_text().splitlines()
    assert lines == ['a.png (7,5,1)', 'b.png (10,20,3)']


def test_generate_meta_info_creates_output_dir(tmp_path):
    """The output file's parent directories are created automatically."""
    img_dir = tmp_path / 'images'
    img_dir.mkdir()
    Image.new('RGB', (4, 4)).save(img_dir / 'img.png')

    meta_info_path = tmp_path / 'nested' / 'dir' / 'meta.txt'
    generate_meta_info(str(img_dir), str(meta_info_path))

    assert meta_info_path.read_text().splitlines() == ['img.png (4,4,3)']


def test_generate_meta_info_empty_folder_raises(tmp_path):
    """An empty input folder raises a clear error instead of writing nothing."""
    img_dir = tmp_path / 'empty'
    img_dir.mkdir()

    with pytest.raises(ValueError):
        generate_meta_info(str(img_dir), str(tmp_path / 'meta.txt'))


def test_default_args_are_div2k(monkeypatch):
    """Running with no CLI arguments reproduces the DIV2K default scenario."""
    monkeypatch.setattr(sys, 'argv', ['generate_meta_info.py'])
    args = generate_meta_info_module.parse_args()

    assert args.input == 'datasets/DIV2K/DIV2K_train_HR_sub/'
    assert args.meta_info == 'basicsr/data/meta_info/meta_info_DIV2K800sub_GT.txt'
    assert args.suffix is None
    assert args.recursive is False
