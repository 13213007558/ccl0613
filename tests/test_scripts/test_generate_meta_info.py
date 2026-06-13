import importlib.util
import os
import subprocess
import sys

import pytest
from PIL import Image

# ---------------------------------------------------------------------------
# Import generate_meta_info without requiring scripts/ to be a package.
# ---------------------------------------------------------------------------
_SCRIPT_PATH = os.path.join(
    os.path.dirname(__file__), '..', '..', 'scripts',
    'data_preparation', 'generate_meta_info.py')
_spec = importlib.util.spec_from_file_location(
    'generate_meta_info', _SCRIPT_PATH)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
generate_meta_info = _mod.generate_meta_info


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _create_image(path, size=(64, 48), mode='RGB'):
    """Create a solid-colour test image."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new(mode, size, color=0)
    img.save(path)


def _read_meta(path):
    """Read meta info file and return list of lines (stripped)."""
    with open(path) as f:
        return [line.strip() for line in f if line.strip()]


# ---------------------------------------------------------------------------
# Tests for generate_meta_info()
# ---------------------------------------------------------------------------

class TestGenerateMetaInfo:

    def test_rgb_images(self, tmp_path):
        """RGB images should produce 3-channel entries."""
        img_dir = tmp_path / 'images'
        _create_image(img_dir / 'a.png', size=(80, 60), mode='RGB')
        _create_image(img_dir / 'b.png', size=(100, 50), mode='RGB')

        out = tmp_path / 'meta.txt'
        generate_meta_info(str(img_dir), str(out))

        lines = _read_meta(out)
        assert len(lines) == 2
        # Sorted by filename
        assert lines[0] == 'a.png (60,80,3)'
        assert lines[1] == 'b.png (50,100,3)'

    def test_grayscale_images(self, tmp_path):
        """Grayscale (L mode) images should produce 1-channel entries."""
        img_dir = tmp_path / 'images'
        _create_image(img_dir / 'gray.png', size=(32, 24), mode='L')

        out = tmp_path / 'meta.txt'
        generate_meta_info(str(img_dir), str(out))

        lines = _read_meta(out)
        assert len(lines) == 1
        assert lines[0] == 'gray.png (24,32,1)'

    def test_mixed_modes(self, tmp_path):
        """A mix of RGB and grayscale images should both appear correctly."""
        img_dir = tmp_path / 'images'
        _create_image(img_dir / 'color.png', size=(40, 30), mode='RGB')
        _create_image(img_dir / 'gray.png', size=(20, 10), mode='L')

        out = tmp_path / 'meta.txt'
        generate_meta_info(str(img_dir), str(out))

        lines = _read_meta(out)
        assert len(lines) == 2
        assert lines[0] == 'color.png (30,40,3)'
        assert lines[1] == 'gray.png (10,20,1)'

    def test_suffix_filter(self, tmp_path):
        """Only files matching the suffix should be included."""
        img_dir = tmp_path / 'images'
        _create_image(img_dir / 'keep.png', size=(16, 16), mode='RGB')
        _create_image(img_dir / 'skip.bmp', size=(16, 16), mode='RGB')

        out = tmp_path / 'meta.txt'
        generate_meta_info(str(img_dir), str(out), suffix='.png')

        lines = _read_meta(out)
        assert len(lines) == 1
        assert 'keep.png' in lines[0]

    def test_empty_directory(self, tmp_path):
        """An empty directory should produce an empty meta info file."""
        img_dir = tmp_path / 'images'
        img_dir.mkdir()

        out = tmp_path / 'meta.txt'
        generate_meta_info(str(img_dir), str(out))

        lines = _read_meta(out)
        assert len(lines) == 0

    def test_creates_parent_dirs(self, tmp_path):
        """Output parent directories should be created automatically."""
        img_dir = tmp_path / 'images'
        _create_image(img_dir / 'a.png', size=(16, 16), mode='RGB')

        out = tmp_path / 'deep' / 'nested' / 'dir' / 'meta.txt'
        generate_meta_info(str(img_dir), str(out))

        assert out.exists()
        lines = _read_meta(out)
        assert len(lines) == 1

    def test_recursive(self, tmp_path):
        """recursive=True should find images in subdirectories."""
        img_dir = tmp_path / 'images'
        _create_image(img_dir / 'a.png', size=(16, 16), mode='RGB')
        _create_image(img_dir / 'sub' / 'b.png', size=(16, 16), mode='RGB')

        out = tmp_path / 'meta.txt'
        generate_meta_info(str(img_dir), str(out), recursive=True)

        lines = _read_meta(out)
        assert len(lines) == 2

    def test_unsupported_mode_raises(self, tmp_path):
        """Images with unsupported modes (e.g. RGBA) should raise ValueError."""
        img_dir = tmp_path / 'images'
        _create_image(img_dir / 'rgba.png', size=(16, 16), mode='RGBA')

        out = tmp_path / 'meta.txt'
        with pytest.raises(ValueError, match='Unsupported image mode'):
            generate_meta_info(str(img_dir), str(out))


# ---------------------------------------------------------------------------
# Tests for the CLI entry point
# ---------------------------------------------------------------------------

class TestCLI:

    def test_cli_with_args(self, tmp_path):
        """The script should be invocable as a CLI with --folder/--output."""
        img_dir = tmp_path / 'images'
        _create_image(img_dir / 'a.png', size=(16, 16), mode='RGB')

        out = tmp_path / 'meta.txt'
        result = subprocess.run(
            [sys.executable, _SCRIPT_PATH,
             '--folder', str(img_dir),
             '--output', str(out)],
            capture_output=True, text=True)

        assert result.returncode == 0, result.stderr
        lines = _read_meta(out)
        assert len(lines) == 1
        assert 'a.png' in lines[0]

    def test_cli_suffix_flag(self, tmp_path):
        """The --suffix flag should filter files."""
        img_dir = tmp_path / 'images'
        _create_image(img_dir / 'yes.png', size=(16, 16), mode='RGB')
        _create_image(img_dir / 'no.bmp', size=(16, 16), mode='RGB')

        out = tmp_path / 'meta.txt'
        result = subprocess.run(
            [sys.executable, _SCRIPT_PATH,
             '--folder', str(img_dir),
             '--output', str(out),
             '--suffix', '.png'],
            capture_output=True, text=True)

        assert result.returncode == 0, result.stderr
        lines = _read_meta(out)
        assert len(lines) == 1
        assert 'yes.png' in lines[0]

    def test_cli_recursive_flag(self, tmp_path):
        """The --recursive flag should find images in subdirectories."""
        img_dir = tmp_path / 'images'
        _create_image(img_dir / 'top.png', size=(16, 16), mode='RGB')
        _create_image(img_dir / 'sub' / 'deep.png', size=(16, 16), mode='RGB')

        out = tmp_path / 'meta.txt'
        result = subprocess.run(
            [sys.executable, _SCRIPT_PATH,
             '--folder', str(img_dir),
             '--output', str(out),
             '--recursive'],
            capture_output=True, text=True)

        assert result.returncode == 0, result.stderr
        lines = _read_meta(out)
        assert len(lines) == 2
