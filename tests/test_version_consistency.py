"""Offline version-consistency check.

Ensures the version string stays in sync across every canonical source
listed in RELEASE.md without requiring a network connection or a real
package install:

  - pyproject.toml  (project.version)
  - cli/__init__.py (__version__)
  - flake.nix       (version attribute in the buildPythonApplication call)
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

PYPROJECT = REPO_ROOT / "pyproject.toml"
INIT_PY = REPO_ROOT / "cli" / "__init__.py"
FLAKE_NIX = REPO_ROOT / "flake.nix"


# ---------------------------------------------------------------------------
# Helpers – each one knows how to pull the version string out of a single
# file using only the standard library so the test works offline.
# ---------------------------------------------------------------------------


def _version_from_pyproject(path: Path) -> str:
    """Return the ``project.version`` value from *pyproject.toml*."""
    text = path.read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not match:
        raise ValueError(f"Could not find 'version' in {path}")
    return match.group(1)


def _version_from_init(path: Path) -> str:
    """Return the ``__version__`` string from *cli/__init__.py*."""
    text = path.read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not match:
        raise ValueError(f"Could not find '__version__' in {path}")
    return match.group(1)


def _version_from_flake(path: Path) -> str:
    """Return the ``version`` attribute inside the Nix derivation."""
    text = path.read_text(encoding="utf-8")
    match = re.search(r'version\s*=\s*"([^"]+)"', text)
    if not match:
        raise ValueError(f"Could not find 'version' in {path}")
    return match.group(1)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestVersionConsistency:
    """All canonical version sources must agree."""

    def test_all_sources_present(self) -> None:
        """Every file listed in RELEASE.md as a version source must exist."""
        for path in (PYPROJECT, INIT_PY, FLAKE_NIX):
            assert path.is_file(), f"Version source missing: {path}"

    @pytest.fixture(autouse=True)
    def _load_versions(self) -> None:
        self.pyproject_version = _version_from_pyproject(PYPROJECT)
        self.init_version = _version_from_init(INIT_PY)
        self.flake_version = _version_from_flake(FLAKE_NIX)

    def test_pyproject_matches_init(self) -> None:
        """pyproject.toml version must match cli/__init__.__version__."""
        assert self.pyproject_version == self.init_version, (
            f"pyproject.toml has {self.pyproject_version!r} but "
            f"cli/__init__.py has {self.init_version!r}"
        )

    def test_pyproject_matches_flake(self) -> None:
        """pyproject.toml version must match flake.nix version."""
        assert self.pyproject_version == self.flake_version, (
            f"pyproject.toml has {self.pyproject_version!r} but "
            f"flake.nix has {self.flake_version!r}"
        )

    def test_version_format(self) -> None:
        """Every version string must be valid semver (MAJOR.MINOR.PATCH)."""
        semver = re.compile(r"^\d+\.\d+\.\d+$")
        for label, ver in [
            ("pyproject.toml", self.pyproject_version),
            ("cli/__init__.py", self.init_version),
            ("flake.nix", self.flake_version),
        ]:
            assert semver.match(ver), (
                f"{label} version {ver!r} is not valid semver (MAJOR.MINOR.PATCH)"
            )
