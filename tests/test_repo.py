"""Tests for managed library repository sync behavior."""

from __future__ import annotations

from pathlib import Path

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


def test_plan_repo_action_reports_clone_when_no_checkout(monkeypatch, tmp_path: Path) -> None:
    """A missing managed checkout should plan a clone without touching git."""

    def fail_git(*_args, **_kwargs):
        raise AssertionError("plan mode must not run git for a clone")

    monkeypatch.setattr(repo, "_run_git_command", fail_git)

    action, reason = repo._plan_repo_action(
        "default",
        "https://github.com/christianlempa/boilerplates-library.git",
        tmp_path / "default",
        branch="main",
        sparse_dir=".",
    )

    assert action is repo.RepoAction.CLONE
    assert "no managed checkout" in reason


def test_plan_repo_action_reports_replace_when_origin_missing(monkeypatch, tmp_path: Path) -> None:
    """An existing checkout with no readable remote should plan a replace."""
    target_path = tmp_path / "default"
    (target_path / ".git").mkdir(parents=True)

    monkeypatch.setattr(repo, "_get_repo_remote_url", lambda _target_path: None)

    action, reason = repo._plan_repo_action(
        "default",
        "https://github.com/christianlempa/boilerplates-library.git",
        target_path,
        branch="main",
        sparse_dir=".",
    )

    assert action is repo.RepoAction.REPLACE
    assert reason == "existing checkout has no readable origin remote"


def test_plan_repo_action_reports_replace_when_origin_changes(monkeypatch, tmp_path: Path) -> None:
    """A checkout whose remote differs from config should plan a replace."""
    target_path = tmp_path / "default"
    (target_path / ".git").mkdir(parents=True)

    monkeypatch.setattr(
        repo,
        "_get_repo_remote_url",
        lambda _target_path: "https://github.com/christianlempa/boilerplates.git",
    )

    action, reason = repo._plan_repo_action(
        "default",
        "https://github.com/christianlempa/boilerplates-library.git",
        target_path,
        branch="main",
        sparse_dir=".",
    )

    assert action is repo.RepoAction.REPLACE
    assert reason == (
        "configured remote changed from https://github.com/christianlempa/boilerplates.git "
        "to https://github.com/christianlempa/boilerplates-library.git"
    )


def test_plan_repo_action_reports_pull_when_remote_matches(monkeypatch, tmp_path: Path) -> None:
    """A checkout matching the configured remote (SSH vs HTTPS) should plan a pull."""
    target_path = tmp_path / "default"
    (target_path / ".git").mkdir(parents=True)

    monkeypatch.setattr(
        repo,
        "_get_repo_remote_url",
        lambda _target_path: "git@github.com:christianlempa/boilerplates-library.git",
    )

    action, reason = repo._plan_repo_action(
        "default",
        "https://github.com/christianlempa/boilerplates-library.git",
        target_path,
        branch="main",
        sparse_dir=".",
    )

    assert action is repo.RepoAction.PULL
    assert "fast-forward pull" in reason
    assert "diverged" in reason


def test_plan_repo_action_performs_no_git_writes(monkeypatch, tmp_path: Path) -> None:
    """Planning a matching checkout must only run read-only git and never write."""
    target_path = tmp_path / "default"
    (target_path / ".git").mkdir(parents=True)

    url = "https://github.com/christianlempa/boilerplates-library.git"
    git_calls: list[list[str]] = []

    def recording_git(args, cwd=None):
        git_calls.append(args)
        if args[:3] == ["remote", "get-url", "origin"]:
            return True, url, ""
        raise AssertionError(f"plan mode ran a non read-only git command: {args}")

    def fail(*_args, **_kwargs):
        raise AssertionError("plan mode must not perform git write operations")

    monkeypatch.setattr(repo, "_run_git_command", recording_git)
    monkeypatch.setattr(repo.shutil, "rmtree", fail)
    monkeypatch.setattr(repo, "_clone_new_repo", fail)
    monkeypatch.setattr(repo, "_pull_repo_updates", fail)
    monkeypatch.setattr(repo, "_replace_repo_checkout", fail)

    action, _reason = repo._plan_repo_action("default", url, target_path, branch="main", sparse_dir=".")

    assert action is repo.RepoAction.PULL
    assert git_calls == [["remote", "get-url", "origin"]]


def test_plan_library_update_skips_disabled(tmp_path: Path) -> None:
    """Disabled libraries are reported as skipped."""
    name, action, reason = repo._plan_library_update(
        {"name": "old", "type": "git", "url": "https://example.com/y.git", "enabled": False},
        tmp_path,
    )

    assert (name, action) == ("old", repo.RepoAction.SKIP)
    assert "disabled" in reason


def test_plan_library_update_marks_static(tmp_path: Path) -> None:
    """Static libraries are reported as needing no git sync."""
    name, action, reason = repo._plan_library_update(
        {"name": "local", "type": "static", "path": "~/templates"},
        tmp_path,
    )

    assert (name, action) == ("local", repo.RepoAction.STATIC)
    assert "static" in reason


def test_plan_library_update_delegates_to_plan_repo_action(monkeypatch, tmp_path: Path) -> None:
    """Git libraries delegate to _plan_repo_action with resolved target/branch/directory."""
    captured: dict = {}

    def fake_plan_repo_action(name, url, target_path, branch, sparse_dir):
        captured.update(name=name, url=url, target_path=target_path, branch=branch, sparse_dir=sparse_dir)
        return repo.RepoAction.PULL, "stub reason"

    monkeypatch.setattr(repo, "_plan_repo_action", fake_plan_repo_action)

    name, action, reason = repo._plan_library_update(
        {
            "name": "default",
            "type": "git",
            "url": "https://example.com/y.git",
            "branch": "develop",
            "directory": "templates",
        },
        tmp_path,
    )

    assert (name, action, reason) == ("default", repo.RepoAction.PULL, "stub reason")
    assert captured == {
        "name": "default",
        "url": "https://example.com/y.git",
        "target_path": tmp_path / "default",
        "branch": "develop",
        "sparse_dir": "templates",
    }


def test_update_plan_mode_makes_no_changes(monkeypatch, tmp_path: Path) -> None:
    """`repo update --plan` reports actions without invoking the execution path."""
    libraries = [
        {
            "name": "default",
            "type": "git",
            "url": "https://github.com/christianlempa/boilerplates-library.git",
            "branch": "main",
            "directory": "library",
        }
    ]

    class FakeConfig:
        def get_libraries(self):
            return libraries

        def get_libraries_path(self):
            return tmp_path

    def fail(*_args, **_kwargs):
        raise AssertionError("plan mode must not run the execution path")

    monkeypatch.setattr(repo, "ConfigManager", FakeConfig)
    monkeypatch.setattr(repo, "_process_library_update", fail)
    monkeypatch.setattr(repo, "_clone_or_pull_repo", fail)

    # The target checkout does not exist under tmp_path, so the plan is a clone with no git calls.
    repo.update(library_name=None, verbose=False, plan=True)
