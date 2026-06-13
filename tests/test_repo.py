"""Tests for managed library repository sync behavior."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from cli.core import repo


def test_clone_or_pull_repo_replaces_checkout_when_origin_changes(monkeypatch, tmp_path: Path) -> None:
    """Existing managed checkouts should be replaced when config points at a new remote."""
    target_path = tmp_path / "default"
    (target_path / ".git").mkdir(parents=True)

    clone_calls: list[tuple[str, str, Path, str | None, str | None, str]] = []

    def fake_get_repo_remote_url(_target_path: Path) -> str:
        return "https://github.com/christianlempa/boilerplates.git"

    def fake_replace_repo_checkout(
        name: str,
        url: str,
        target_path: Path,
        branch: str | None,
        sparse_dir: str | None,
        *,
        reason: str,
    ) -> tuple[bool, str]:
        clone_calls.append((name, url, target_path, branch, sparse_dir, reason))
        return True, "recloned"

    monkeypatch.setattr(repo, "_get_repo_remote_url", fake_get_repo_remote_url)
    monkeypatch.setattr(repo, "_replace_repo_checkout", fake_replace_repo_checkout)

    success, message = repo._clone_or_pull_repo(
        "default",
        "https://github.com/christianlempa/boilerplates-library.git",
        target_path,
        branch="main",
        sparse_dir=".",
    )

    assert success is True
    assert message == "recloned"
    assert clone_calls == [
        (
            "default",
            "https://github.com/christianlempa/boilerplates-library.git",
            target_path,
            "main",
            ".",
            "configured remote changed from https://github.com/christianlempa/boilerplates.git to "
            "https://github.com/christianlempa/boilerplates-library.git",
        )
    ]


def test_clone_or_pull_repo_replaces_checkout_after_diverged_pull(monkeypatch, tmp_path: Path) -> None:
    """Fast-forward failures should fall back to a fresh managed clone."""
    target_path = tmp_path / "default"
    (target_path / ".git").mkdir(parents=True)

    clone_calls: list[str] = []

    monkeypatch.setattr(
        repo, "_get_repo_remote_url", lambda _target_path: "git@github.com:ChristianLempa/boilerplates-library.git"
    )
    monkeypatch.setattr(
        repo,
        "_pull_repo_updates",
        lambda _name, _target_path, _branch: (
            False,
            "Pull failed: fatal: Not possible to fast-forward, aborting.",
        ),
    )

    def fake_replace_repo_checkout(
        name: str,
        url: str,
        target_path: Path,
        branch: str | None,
        sparse_dir: str | None,
        *,
        reason: str,
    ) -> tuple[bool, str]:
        clone_calls.append(reason)
        return True, "recloned after divergence"

    monkeypatch.setattr(repo, "_replace_repo_checkout", fake_replace_repo_checkout)

    success, message = repo._clone_or_pull_repo(
        "default",
        "https://github.com/christianlempa/boilerplates-library.git",
        target_path,
        branch="main",
        sparse_dir=".",
    )

    assert success is True
    assert message == "recloned after divergence"
    assert clone_calls == ["managed checkout diverged from origin"]


def _make_config(tmp_path: Path, libraries: list[dict]) -> MagicMock:
    """Create a mock ConfigManager with the given libraries."""
    config = MagicMock()
    config.get_libraries.return_value = libraries
    config.get_libraries_path.return_value = tmp_path / "libraries"
    config.config_path = tmp_path / "config.yaml"
    return config


def test_build_library_entries_git_available(tmp_path: Path) -> None:
    """Git library with existing path should be 'available'."""
    lib_dir = tmp_path / "libraries" / "default"
    lib_dir.mkdir(parents=True)

    libraries = [
        {
            "name": "default",
            "type": "git",
            "url": "https://github.com/user/repo.git",
            "branch": "main",
            "directory": ".",
            "enabled": True,
        }
    ]
    config = _make_config(tmp_path, libraries)

    entries = repo._build_library_entries(libraries, config)

    assert len(entries) == 1
    assert entries[0]["name"] == "default"
    assert entries[0]["type"] == "git"
    assert entries[0]["url_or_path"] == "https://github.com/user/repo.git"
    assert entries[0]["branch"] == "main"
    assert entries[0]["directory"] == "."
    assert entries[0]["enabled"] is True
    assert entries[0]["status"] == "available"


def test_build_library_entries_git_not_found(tmp_path: Path) -> None:
    """Git library without cloned path should be 'not found'."""
    libraries = [
        {
            "name": "missing",
            "type": "git",
            "url": "https://github.com/user/repo.git",
            "enabled": True,
        }
    ]
    config = _make_config(tmp_path, libraries)

    entries = repo._build_library_entries(libraries, config)

    assert entries[0]["status"] == "not found"
    assert entries[0]["enabled"] is True


def test_build_library_entries_disabled(tmp_path: Path) -> None:
    """Disabled library should be 'disabled' regardless of path."""
    libraries = [
        {
            "name": "disabled-lib",
            "type": "git",
            "url": "https://github.com/user/repo.git",
            "enabled": False,
        }
    ]
    config = _make_config(tmp_path, libraries)

    entries = repo._build_library_entries(libraries, config)

    assert entries[0]["status"] == "disabled"
    assert entries[0]["enabled"] is False


def test_build_library_entries_static(tmp_path: Path) -> None:
    """Static library should use path and have null branch/directory."""
    static_dir = tmp_path / "static-templates"
    static_dir.mkdir()

    libraries = [
        {
            "name": "local",
            "type": "static",
            "path": str(static_dir),
            "enabled": True,
        }
    ]
    config = _make_config(tmp_path, libraries)

    entries = repo._build_library_entries(libraries, config)

    assert entries[0]["type"] == "static"
    assert entries[0]["url_or_path"] == str(static_dir)
    assert entries[0]["branch"] is None
    assert entries[0]["directory"] is None
    assert entries[0]["status"] == "available"


def test_build_library_entries_multiple(tmp_path: Path) -> None:
    """Multiple libraries should all be included."""
    libraries = [
        {"name": "lib1", "type": "git", "url": "https://example.com/lib1.git", "enabled": True},
        {"name": "lib2", "type": "git", "url": "https://example.com/lib2.git", "enabled": False},
        {"name": "lib3", "type": "static", "path": "/nonexistent", "enabled": True},
    ]
    config = _make_config(tmp_path, libraries)

    entries = repo._build_library_entries(libraries, config)

    assert len(entries) == 3
    assert [e["name"] for e in entries] == ["lib1", "lib2", "lib3"]
    assert entries[0]["status"] == "not found"
    assert entries[1]["status"] == "disabled"
    assert entries[2]["status"] == "not found"


def test_list_json_output(tmp_path: Path, monkeypatch, capsys) -> None:
    """list() with --json should output valid JSON."""
    libraries = [
        {
            "name": "test-lib",
            "type": "git",
            "url": "https://github.com/user/repo.git",
            "branch": "main",
            "directory": ".",
            "enabled": True,
        }
    ]
    config = _make_config(tmp_path, libraries)
    monkeypatch.setattr(repo, "ConfigManager", lambda: config)

    # Mock display.text to capture output
    output_lines = []
    monkeypatch.setattr(repo.display, "text", lambda text, **kwargs: output_lines.append(text))

    repo.list(json_output=True)

    assert len(output_lines) == 1
    parsed = json.loads(output_lines[0])
    assert isinstance(parsed, list)
    assert len(parsed) == 1
    assert parsed[0]["name"] == "test-lib"
    assert parsed[0]["type"] == "git"
    assert "enabled" in parsed[0]
    assert "status" in parsed[0]


def test_list_table_output(tmp_path: Path, monkeypatch) -> None:
    """list() without --json should use table (default behavior)."""
    libraries = [
        {"name": "test-lib", "type": "git", "url": "https://example.com/repo.git", "enabled": True}
    ]
    config = _make_config(tmp_path, libraries)
    monkeypatch.setattr(repo, "ConfigManager", lambda: config)

    table_printed = []
    monkeypatch.setattr(repo.display, "print_table", lambda t: table_printed.append(t))

    repo.list(json_output=False)

    assert len(table_printed) == 1
    assert table_printed[0].title == "Configured Libraries"

