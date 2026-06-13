"""Tests for managed library repository sync behavior."""

from __future__ import annotations

from pathlib import Path

from cli.core import library, repo
from cli.core.config import ConfigManager, LibraryConfig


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
# Static library path resolution and `repo add` validation
# ---------------------------------------------------------------------------


def _write_template(template_dir: Path) -> None:
    """Create a minimal valid template (template.json + files/) at the given dir."""
    (template_dir / "files").mkdir(parents=True, exist_ok=True)
    (template_dir / "template.json").write_text("{}", encoding="utf-8")


def _make_library_root(root: Path, modules: tuple[str, ...] = ("compose",)) -> Path:
    """Build a template library root: root/<module>/example/template.json."""
    for module in modules:
        _write_template(root / module / "example")
    return root


def _make_config(tmp_path: Path) -> ConfigManager:
    """Create a ConfigManager backed by a fresh temp config file."""
    return ConfigManager(config_path=tmp_path / "config.yaml")


def test_is_template_library_root_accepts_real_root(tmp_path: Path) -> None:
    root = _make_library_root(tmp_path / "lib", modules=("compose", "terraform"))
    assert library.is_template_library_root(root) is True


def test_is_template_library_root_rejects_empty_directory(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert library.is_template_library_root(empty) is False


def test_is_template_library_root_rejects_single_template_directory(tmp_path: Path) -> None:
    root = _make_library_root(tmp_path / "lib")
    # Pointing straight at one template directory must not count as a root.
    assert library.is_template_library_root(root / "compose" / "example") is False


def test_is_template_library_root_rejects_module_directory(tmp_path: Path) -> None:
    root = _make_library_root(tmp_path / "lib")
    # A single module directory (one level too deep) is not a library root either.
    assert library.is_template_library_root(root / "compose") is False


def test_is_template_library_root_rejects_missing_path(tmp_path: Path) -> None:
    assert library.is_template_library_root(tmp_path / "does-not-exist") is False


def test_resolve_static_library_root_modern_layout(tmp_path: Path) -> None:
    root = _make_library_root(tmp_path / "lib")
    assert library.resolve_static_library_root(root) == root


def test_resolve_static_library_root_old_style_library_subdir(tmp_path: Path) -> None:
    base = tmp_path / "external"
    _make_library_root(base / "library")
    assert library.resolve_static_library_root(base) == base / "library"


def test_resolve_static_library_root_rejects_empty(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert library.resolve_static_library_root(empty) is None


def test_resolve_static_library_root_rejects_single_template(tmp_path: Path) -> None:
    root = _make_library_root(tmp_path / "lib")
    assert library.resolve_static_library_root(root / "compose" / "example") is None


def test_get_library_path_for_static_resolves_old_style(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    base = tmp_path / "external"
    _make_library_root(base / "library")
    assert repo._get_library_path_for_static({"path": str(base)}, cfg) == base / "library"


def test_get_library_path_for_static_resolves_relative_to_config(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)  # config lives at tmp_path/config.yaml
    _make_library_root(tmp_path / "mylib")
    resolved = repo._get_library_path_for_static({"path": "mylib"}, cfg)
    assert resolved == (tmp_path / "mylib").resolve()


def test_add_static_rejects_empty_directory(tmp_path: Path, monkeypatch) -> None:
    cfg = _make_config(tmp_path)
    monkeypatch.setattr(repo, "ConfigManager", lambda: cfg)
    empty = tmp_path / "empty"
    empty.mkdir()

    repo.add("bad", library_type="static", path=str(empty), enabled=True, sync=False)

    assert cfg.get_library_by_name("bad") is None


def test_add_static_rejects_single_template_directory(tmp_path: Path, monkeypatch) -> None:
    cfg = _make_config(tmp_path)
    monkeypatch.setattr(repo, "ConfigManager", lambda: cfg)
    root = _make_library_root(tmp_path / "lib")

    repo.add("bad", library_type="static", path=str(root / "compose" / "example"), enabled=True, sync=False)

    assert cfg.get_library_by_name("bad") is None


def test_add_static_rejects_missing_path(tmp_path: Path, monkeypatch) -> None:
    cfg = _make_config(tmp_path)
    monkeypatch.setattr(repo, "ConfigManager", lambda: cfg)

    repo.add("bad", library_type="static", path=str(tmp_path / "nope"), enabled=True, sync=False)

    assert cfg.get_library_by_name("bad") is None


def test_add_static_accepts_template_library_root(tmp_path: Path, monkeypatch) -> None:
    cfg = _make_config(tmp_path)
    monkeypatch.setattr(repo, "ConfigManager", lambda: cfg)
    root = _make_library_root(tmp_path / "lib")

    repo.add("good", library_type="static", path=str(root), enabled=True, sync=False)

    entry = cfg.get_library_by_name("good")
    assert entry is not None
    assert entry["type"] == "static"
    assert entry["path"] == str(root)


def test_add_static_accepts_old_style_library_subdir(tmp_path: Path, monkeypatch) -> None:
    cfg = _make_config(tmp_path)
    monkeypatch.setattr(repo, "ConfigManager", lambda: cfg)
    base = tmp_path / "external"
    _make_library_root(base / "library")

    repo.add("legacy", library_type="static", path=str(base), enabled=True, sync=False)

    entry = cfg.get_library_by_name("legacy")
    assert entry is not None
    assert entry["path"] == str(base)
    # The stored raw path must resolve back to the library/ subdir at read time.
    assert repo._get_library_path_for_static(entry, cfg) == base / "library"


def test_library_manager_resolves_old_style_static(tmp_path: Path, monkeypatch) -> None:
    cfg = _make_config(tmp_path)
    base = tmp_path / "external"
    _make_library_root(base / "library")
    cfg.add_library(LibraryConfig(name="ext", library_type="static", path=str(base), enabled=True))
    cfg.update_library("default", enabled=False)  # avoid touching the managed git default
    monkeypatch.setattr(library, "ConfigManager", lambda: cfg)

    manager = library.LibraryManager()

    loaded = {lib.name: lib.path for lib in manager.libraries}
    assert loaded.get("ext") == base / "library"
