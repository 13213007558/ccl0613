"""Integration tests for the legacy api."""
from __future__ import annotations

from flake8.api import legacy


def test_legacy_api(tmpdir):
    """A basic end-to-end test for the legacy api reporting errors."""
    with tmpdir.as_cwd():
        t_py = tmpdir.join("t.py")
        t_py.write("import os  # unused import\n")

        style_guide = legacy.get_style_guide()
        report = style_guide.check_files([t_py.strpath])
        assert report.total_errors == 1


def test_legacy_api_with_explicit_config_file(tmpdir):
    """An explicit config file is loaded as the authoritative config."""
    cfg = tmpdir.join("custom.cfg")
    cfg.write("[flake8]\nmax_line_length = 120\n")

    style_guide = legacy.get_style_guide(config_file=cfg.strpath)
    assert style_guide.options.max_line_length == 120


def test_legacy_api_kwargs_override_explicit_config_file(tmpdir):
    """Keyword arguments take precedence over the explicit config file."""
    cfg = tmpdir.join("custom.cfg")
    cfg.write("[flake8]\nmax_line_length = 120\n")

    style_guide = legacy.get_style_guide(
        config_file=cfg.strpath, max_line_length=100,
    )
    assert style_guide.options.max_line_length == 100


def test_legacy_api_explicit_config_file_affects_checks(tmpdir):
    """Options from the explicit config file are honored end-to-end."""
    with tmpdir.as_cwd():
        cfg = tmpdir.join("custom.cfg")
        cfg.write("[flake8]\nextend_ignore = F401\n")
        t_py = tmpdir.join("t.py")
        t_py.write("import os  # unused import\n")

        style_guide = legacy.get_style_guide(config_file=cfg.strpath)
        report = style_guide.check_files([t_py.strpath])
        assert report.total_errors == 0
