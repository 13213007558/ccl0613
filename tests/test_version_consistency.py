"""Version consistency checks to catch release-version drift early.

These tests run entirely offline: they require no network access and no real
package installation. They statically read the version declared in each place
that must be kept in sync, plus the value the CLI actually prints.

The release version is declared independently in several spots that are easy to
forget to update together:

- ``pyproject.toml`` -> ``[project].version`` (sdist/wheel metadata)
- ``cli/__init__.py`` -> ``__version__`` (the value printed by ``--version``)
- ``flake.nix`` -> ``version`` (the Nix package version)

The release workflow already validates pyproject/cli against the git tag, but
only at tag-push time and it does not look at ``flake.nix``. These tests close
that gap so drift is caught locally and in PR CI via ``python3 -m pytest``.
"""

from __future__ import annotations

import re
from pathlib import Path

# Importing ``__version__`` mirrors exactly what the CLI prints for ``--version``
# (see cli/__main__.py), without invoking the installed entry point.
from cli import __version__ as cli_version

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover - fallback for Python < 3.11
    tomllib = None

REPO_ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = REPO_ROOT / "pyproject.toml"
FLAKE = REPO_ROOT / "flake.nix"

# Permissive semantic-version shape: major.minor.patch with an optional
# pre-release / post suffix (e.g. "0.2.1", "1.0.0-1", "1.2.0rc1").
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-.+].+)?$")


def _read_pyproject_version() -> str:
    """Return ``[project].version`` from pyproject.toml."""
    text = PYPROJECT.read_text(encoding="utf-8")
    if tomllib is not None:
        return str(tomllib.loads(text)["project"]["version"])
    # Fallback for interpreters without tomllib. Anchoring on ``^version``
    # avoids matching keys such as ``target-version``.
    match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
    if match is None:
        raise AssertionError("Could not find [project].version in pyproject.toml")
    return match.group(1)


def _read_flake_version() -> str:
    """Return the ``version`` declared in flake.nix."""
    text = FLAKE.read_text(encoding="utf-8")
    matches = re.findall(r'(?m)^\s*version\s*=\s*"([^"]+)"\s*;', text)
    if not matches:
        raise AssertionError('Could not find a `version = "...";` assignment in flake.nix')
    distinct = set(matches)
    if len(distinct) != 1:
        raise AssertionError(f"flake.nix declares conflicting versions: {sorted(distinct)}")
    return matches[0]


def _declared_versions() -> dict[str, str]:
    """Map each source to the version string it declares."""
    return {
        "pyproject.toml": _read_pyproject_version(),
        "cli/__init__.py (__version__)": cli_version,
        "flake.nix": _read_flake_version(),
    }


def test_declared_versions_are_consistent() -> None:
    """All declared version strings must be identical to prevent drift."""
    versions = _declared_versions()
    reference = versions["pyproject.toml"]
    mismatched = {source: value for source, value in versions.items() if value != reference}
    assert not mismatched, "Version drift detected; all sources must match:\n" + "\n".join(
        f"  {source}: {value}" for source, value in versions.items()
    )


def test_declared_versions_look_like_semver() -> None:
    """Each declared version should be a sane, non-empty semantic version."""
    for source, value in _declared_versions().items():
        assert value, f"{source} declares an empty version"
        assert _VERSION_RE.match(value), f"{source} declares an unexpected version format: {value!r}"
