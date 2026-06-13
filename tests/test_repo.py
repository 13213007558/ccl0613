"""Tests for managed library repository sync behavior."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from cli.core import repo


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class _FakeProgress:
    """Minimal stand-in for the Rich progress context used by _process_library_update."""

    def add_task(self, *args, **kwargs):
        return "task"

    def remove_task(self, *args, **kwargs):
        pass


# ---------------------------------------------------------------------------
# _clone_or_pull_repo – existing tests
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# _plan_clone_or_pull – dry-run / plan-mode tests
# ---------------------------------------------------------------------------

URL_LIB = "https://github.com/christianlempa/boilerplates-library.git"


def test_plan_clone_new_repo(tmp_path: Path) -> None:
    """No existing checkout → plan should report 'clone'."""
    target = tmp_path / "default"  # does not exist
    action, reason = repo._plan_clone_or_pull("default", URL_LIB, target, branch="main", sparse_dir=".")
    assert action == "clone"
    assert "new checkout" in reason
    assert URL_LIB in reason


def test_plan_clone_sparse(tmp_path: Path) -> None:
    """No existing checkout with sparse_dir → plan should mention sparse."""
    target = tmp_path / "mylib"  # does not exist
    action, reason = repo._plan_clone_or_pull("mylib", URL_LIB, target, branch="main", sparse_dir="terraform")
    assert action == "clone"
    assert "sparse" in reason
    assert "terraform" in reason


def test_plan_pull_matching_remote(monkeypatch, tmp_path: Path) -> None:
    """Existing checkout with matching remote → plan should report 'pull'."""
    target = tmp_path / "default"
    (target / ".git").mkdir(parents=True)

    monkeypatch.setattr(repo, "_get_repo_remote_url", lambda _: URL_LIB)

    action, reason = repo._plan_clone_or_pull("default", URL_LIB, target, branch="main", sparse_dir=".")
    assert action == "pull"
    assert "fast-forward" in reason


def test_plan_pull_matching_remote_normalized(monkeypatch, tmp_path: Path) -> None:
    """SSH vs HTTPS URLs that normalize to the same value → 'pull'."""
    target = tmp_path / "default"
    (target / ".git").mkdir(parents=True)

    monkeypatch.setattr(
        repo,
        "_get_repo_remote_url",
        lambda _: "git@github.com:ChristianLempa/boilerplates-library.git",
    )

    action, reason = repo._plan_clone_or_pull("default", URL_LIB, target, branch="main", sparse_dir=".")
    assert action == "pull"


def test_plan_replace_remote_changed(monkeypatch, tmp_path: Path) -> None:
    """Existing checkout with different remote → plan should report 'replace'."""
    target = tmp_path / "default"
    (target / ".git").mkdir(parents=True)

    monkeypatch.setattr(
        repo,
        "_get_repo_remote_url",
        lambda _: "https://github.com/christianlempa/boilerplates.git",
    )

    action, reason = repo._plan_clone_or_pull("default", URL_LIB, target, branch="main", sparse_dir=".")
    assert action == "replace"
    assert "changed" in reason


def test_plan_replace_no_remote(monkeypatch, tmp_path: Path) -> None:
    """Existing checkout where git remote get-url fails → 'replace'."""
    target = tmp_path / "default"
    (target / ".git").mkdir(parents=True)

    monkeypatch.setattr(repo, "_get_repo_remote_url", lambda _: None)

    action, reason = repo._plan_clone_or_pull("default", URL_LIB, target, branch="main", sparse_dir=".")
    assert action == "replace"
    assert "no readable origin" in reason


def test_plan_default_branch(tmp_path: Path) -> None:
    """When branch is None, plan should default to 'main'."""
    target = tmp_path / "default"
    action, reason = repo._plan_clone_or_pull("default", URL_LIB, target, branch=None, sparse_dir=".")
    assert action == "clone"
    assert "main" in reason


# ---------------------------------------------------------------------------
# _process_library_update – dry-run integration
# ---------------------------------------------------------------------------

def test_process_library_update_dry_run_skip_disabled(tmp_path: Path) -> None:
    """Disabled library → skipped even in dry-run."""
    lib = {"name": "disabled-lib", "type": "git", "enabled": False, "url": URL_LIB, "branch": "main", "directory": "."}
    name, message, success = repo._process_library_update(
        lib, tmp_path, _FakeProgress(), verbose=False, dry_run=True
    )
    assert name == "disabled-lib"
    assert "disabled" in message.lower()
    assert success is False


def test_process_library_update_dry_run_skip_static(tmp_path: Path) -> None:
    """Static library → N/A even in dry-run."""
    lib = {"name": "static-lib", "type": "static", "enabled": True, "path": "/some/path"}
    name, message, success = repo._process_library_update(
        lib, tmp_path, _FakeProgress(), verbose=False, dry_run=True
    )
    assert name == "static-lib"
    assert "static" in message.lower()
    assert success is True


def test_process_library_update_dry_run_clone(monkeypatch, tmp_path: Path) -> None:
    """Git library with no existing checkout → dry-run reports clone."""
    lib = {"name": "new-lib", "type": "git", "enabled": True, "url": URL_LIB, "branch": "main", "directory": "."}
    name, message, success = repo._process_library_update(
        lib, tmp_path, _FakeProgress(), verbose=False, dry_run=True
    )
    assert name == "new-lib"
    assert "[dry-run] clone" in message
    assert success is True


def test_process_library_update_dry_run_replace(monkeypatch, tmp_path: Path) -> None:
    """Git library with changed remote → dry-run reports replace."""
    target = tmp_path / "changed-lib"
    (target / ".git").mkdir(parents=True)

    monkeypatch.setattr(
        repo, "_get_repo_remote_url", lambda _: "https://github.com/old/repo.git"
    )

    lib = {"name": "changed-lib", "type": "git", "enabled": True, "url": URL_LIB, "branch": "main", "directory": "."}
    name, message, success = repo._process_library_update(
        lib, tmp_path, _FakeProgress(), verbose=False, dry_run=True
    )
    assert name == "changed-lib"
    assert "[dry-run] replace" in message
    assert success is True


def test_plan_mode_no_git_write_operations(monkeypatch, tmp_path: Path) -> None:
    """Dry-run must never call git with write operations (clone, pull, fetch, init, etc.)."""
    target = tmp_path / "default"
    (target / ".git").mkdir(parents=True)

    git_calls: list[list[str]] = []

    def tracking_run_git(args, cwd=None):
        git_calls.append(args)
        # Simulate a working remote get-url
        if args[:2] == ["remote", "get-url"]:
            return True, URL_LIB, ""
        return False, "", "should not be called in dry-run"

    monkeypatch.setattr(repo, "_run_git_command", tracking_run_git)

    # Run the plan for a git library that has an existing checkout with matching remote
    action, reason = repo._plan_clone_or_pull("default", URL_LIB, target, branch="main", sparse_dir=".")

    assert action == "pull"
    # Only read-only git commands should have been issued
    for call in git_calls:
        assert call[0] in ("remote",), f"Unexpected git write operation: {call}"
