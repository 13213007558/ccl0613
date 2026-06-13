"""Tests for static library path validation and old-style library/ fallback."""

from __future__ import annotations

import json
from pathlib import Path

from cli.core.repo import (
    _fallback_template_root,
    _looks_like_template_root,
    _validate_static_library_path,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_template_module(
    root: Path,
    module: str = "compose",
    template: str = "demo",
    *,
    slug: str | None = None,
    kind: str | None = None,
) -> None:
    """Create a minimal ``<root>/<module>/<template>/template.json`` tree."""
    template_dir = root / module / template
    template_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "slug": slug or template,
        "kind": kind or module,
        "metadata": {"name": template, "description": "test template"},
        "variables": [],
    }
    (template_dir / "template.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )


# ===================================================================
# _looks_like_template_root
# ===================================================================


class TestLooksLikeTemplateRoot:
    def test_directory_with_subdirectories(self, tmp_path: Path) -> None:
        (tmp_path / "compose").mkdir()
        assert _looks_like_template_root(tmp_path) is True

    def test_empty_directory(self, tmp_path: Path) -> None:
        assert _looks_like_template_root(tmp_path) is False

    def test_nonexistent_path(self, tmp_path: Path) -> None:
        assert _looks_like_template_root(tmp_path / "nope") is False

    def test_file_instead_of_directory(self, tmp_path: Path) -> None:
        f = tmp_path / "file.txt"
        f.write_text("hello")
        assert _looks_like_template_root(f) is False


# ===================================================================
# _fallback_template_root  (old-style library/ compat)
# ===================================================================


class TestFallbackTemplateRoot:
    def test_returns_path_when_it_is_a_template_root(self, tmp_path: Path) -> None:
        (tmp_path / "compose").mkdir()
        assert _fallback_template_root(tmp_path) == tmp_path

    def test_returns_parent_for_library_suffix(self, tmp_path: Path) -> None:
        """When <root>/library exists but is empty, parent should be used."""
        _make_template_module(tmp_path)
        lib_dir = tmp_path / "library"
        lib_dir.mkdir()

        assert _fallback_template_root(lib_dir) == tmp_path

    def test_returns_parent_when_library_dir_missing(self, tmp_path: Path) -> None:
        """When <root>/library does not exist at all but parent has templates."""
        _make_template_module(tmp_path)
        missing = tmp_path / "library"  # does NOT exist

        assert _fallback_template_root(missing) == tmp_path

    def test_returns_none_for_unrelated_empty_dir(self, tmp_path: Path) -> None:
        empty = tmp_path / "empty"
        empty.mkdir()
        assert _fallback_template_root(empty) is None

    def test_returns_none_when_path_missing_and_not_library(self, tmp_path: Path) -> None:
        assert _fallback_template_root(tmp_path / "nonexistent") is None


# ===================================================================
# _validate_static_library_path
# ===================================================================


class TestValidateStaticLibraryPath:
    """Each test passes *tmp_path* as the config_dir so that relative paths
    resolve inside the test's temporary directory.
    """

    # -- happy paths -------------------------------------------------------

    def test_valid_template_root(self, tmp_path: Path) -> None:
        _make_template_module(tmp_path)
        resolved, error = _validate_static_library_path(str(tmp_path), tmp_path)
        assert error is None
        assert resolved == tmp_path

    def test_valid_root_with_multiple_modules(self, tmp_path: Path) -> None:
        _make_template_module(tmp_path, "compose", "nginx")
        _make_template_module(tmp_path, "terraform", "vpc")
        resolved, error = _validate_static_library_path(str(tmp_path), tmp_path)
        assert error is None
        assert resolved == tmp_path

    def test_relative_path(self, tmp_path: Path) -> None:
        """Relative paths should resolve against config_dir."""
        lib = tmp_path / "my-templates"
        _make_template_module(lib)
        resolved, error = _validate_static_library_path("./my-templates", tmp_path)
        assert error is None
        assert resolved is not None
        assert resolved.name == "my-templates"

    # -- old-style library/ compat -----------------------------------------

    def test_library_suffix_existing_dir_resolves_to_parent(self, tmp_path: Path) -> None:
        """Old-style ``<repo>/library`` (directory exists, empty) → parent."""
        _make_template_module(tmp_path)
        lib_dir = tmp_path / "library"
        lib_dir.mkdir()

        resolved, error = _validate_static_library_path(str(lib_dir), tmp_path)
        assert error is None
        assert resolved == tmp_path

    def test_library_suffix_nonexistent_resolves_to_parent(self, tmp_path: Path) -> None:
        """Old-style ``<repo>/library`` (directory does not exist) → parent."""
        _make_template_module(tmp_path)
        missing = tmp_path / "library"

        resolved, error = _validate_static_library_path(str(missing), tmp_path)
        assert error is None
        assert resolved == tmp_path

    def test_library_suffix_both_have_templates_prefers_given(self, tmp_path: Path) -> None:
        """When both ``library/`` and the parent have templates, the given
        path wins (it is already a valid template root)."""
        _make_template_module(tmp_path, "compose", "parent-tpl")
        lib_dir = tmp_path / "library"
        _make_template_module(lib_dir, "compose", "child-tpl")

        resolved, error = _validate_static_library_path(str(lib_dir), tmp_path)
        assert error is None
        assert resolved == lib_dir

    # -- error paths -------------------------------------------------------

    def test_empty_directory(self, tmp_path: Path) -> None:
        empty = tmp_path / "empty"
        empty.mkdir()
        resolved, error = _validate_static_library_path(str(empty), tmp_path)
        assert resolved is None
        assert error is not None
        assert "empty directory" in error

    def test_nonexistent_path(self, tmp_path: Path) -> None:
        resolved, error = _validate_static_library_path(
            str(tmp_path / "does-not-exist"), tmp_path
        )
        assert resolved is None
        assert error is not None
        assert "does not exist" in error

    def test_no_subdirectories_at_all(self, tmp_path: Path) -> None:
        """A directory that contains only files, not subdirectories."""
        flat = tmp_path / "flat"
        flat.mkdir()
        (flat / "readme.md").write_text("hello")

        resolved, error = _validate_static_library_path(str(flat), tmp_path)
        assert resolved is None
        assert error is not None
        assert "no subdirectories" in error

    def test_subdirs_exist_but_no_template_manifests(self, tmp_path: Path) -> None:
        """Subdirectories exist but none contain ``template.json``."""
        lib = tmp_path / "lib"
        (lib / "compose" / "demo").mkdir(parents=True)
        # No template.json written

        resolved, error = _validate_static_library_path(str(lib), tmp_path)
        assert resolved is None
        assert error is not None
        assert "template.json" in error or "structure" in error

    def test_old_style_library_with_no_templates_anywhere(self, tmp_path: Path) -> None:
        """Old-style ``library/`` exists, but neither it nor the parent has
        valid templates."""
        repo_dir = tmp_path / "repo"
        (repo_dir / "library").mkdir(parents=True)
        # Parent has a subdir but no template.json
        (repo_dir / "docs").mkdir()

        resolved, error = _validate_static_library_path(
            str(repo_dir / "library"), tmp_path
        )
        assert resolved is None
        assert error is not None

    def test_nonexistent_path_not_named_library(self, tmp_path: Path) -> None:
        """A missing path whose name is not ``library`` cannot be recovered."""
        resolved, error = _validate_static_library_path(
            str(tmp_path / "random-name"), tmp_path
        )
        assert resolved is None
        assert error is not None
        assert "does not exist" in error
