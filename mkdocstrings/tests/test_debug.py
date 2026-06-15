"""Tests for the build debug snapshot."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from mkdocstrings._internal import debug

if TYPE_CHECKING:
    from mkdocstrings import MkdocstringsPlugin


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://user:t0ken@host.example.com/objects.inv", "https://host.example.com"),
        ("https://host.example.com:8443/a/b?key=secret#frag", "https://host.example.com:8443"),
        ("ftp://u:p@example.org/x", "ftp://example.org"),
        ("not-a-url", "<redacted-url>"),
        ("docs.example.com/objects.inv", "<redacted-url>"),
    ],
)
def test_redact_url(url: str, expected: str) -> None:
    """URLs are reduced to scheme and host, dropping credentials, tokens and paths."""
    redacted = debug._redact_url(url)
    assert redacted == expected
    for secret in ("t0ken", "secret", "user:", ":p@", "objects.inv"):
        assert secret not in redacted


def test_redact_path_none() -> None:
    """A `None` path stays `None`."""
    assert debug._redact_path(None) is None


def test_redact_path_relative_to_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A path under the current working directory becomes relative."""
    monkeypatch.setattr(debug, "TEMPLATES_DIRS", ())
    monkeypatch.chdir(tmp_path)
    assert debug._redact_path(tmp_path / "docs" / "templates") == str(Path("docs", "templates"))


def test_redact_path_collapses_home(monkeypatch: pytest.MonkeyPatch) -> None:
    """A path under the home directory is collapsed to `~`, hiding the username."""
    monkeypatch.setattr(debug, "TEMPLATES_DIRS", ())
    home = Path.home()
    redacted = debug._redact_path(home / "private" / "venv" / "lib")
    assert redacted == str(Path("~", "private", "venv", "lib"))
    assert str(home) not in redacted


def test_redact_path_uses_templates_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A path under a handler templates root is made relative to that root."""
    monkeypatch.setattr(debug, "TEMPLATES_DIRS", (tmp_path,))
    redacted = debug._redact_path(tmp_path / "python" / "templates" / "material")
    assert redacted == str(Path("python", "templates", "material"))


def _snapshot(plugin: MkdocstringsPlugin) -> str:
    # Handlers are instantiated lazily, so force one to exist before snapshotting.
    plugin.get_handler("python")
    return plugin.build_snapshot()


def test_snapshot_contains_expected_sections(plugin: MkdocstringsPlugin) -> None:
    """The snapshot reports config, handlers, inventory, extensions and template paths."""
    snapshot = _snapshot(plugin)
    for heading in (
        "Plugin configuration",
        "default handler",
        "Initialized handlers",
        "Object inventory",
        "entries",
        "Markdown extensions",
        "Template search paths",
        "Environment",
    ):
        assert heading in snapshot
    # The default handler and at least the `toc` extension are visible.
    assert "`python`" in snapshot
    assert "`toc`" in snapshot
    # Wrapped in a collapsible block for easy pasting into issues.
    assert snapshot.startswith("<details>")
    assert snapshot.rstrip().endswith("</details>")


def test_snapshot_omits_environment_variable_values(
    plugin: MkdocstringsPlugin,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Environment variable names are shown, but never their values."""
    monkeypatch.setenv("MKDOCSTRINGS_SECRET_TOKEN", "s3cr3t-value")
    snapshot = _snapshot(plugin)
    assert "MKDOCSTRINGS_SECRET_TOKEN" in snapshot
    assert "s3cr3t-value" not in snapshot
    assert "values are omitted" in snapshot


def test_snapshot_omits_absolute_local_paths(plugin: MkdocstringsPlugin) -> None:
    """No absolute home path leaks; template paths are reported relatively."""
    snapshot = _snapshot(plugin)
    assert str(Path.home()) not in snapshot
    # The python handler's templates directory is still reported (relativized).
    assert "templates" in snapshot


def test_snapshot_redacts_inventory_urls(
    plugin: MkdocstringsPlugin,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Authentication info in inventory URLs is stripped to the bare host."""
    handler = plugin.get_handler("python")
    monkeypatch.setattr(
        handler,
        "get_inventory_urls",
        lambda: [("https://user:p4ss@inv.example.com/objects.inv?token=xyz", {})],
    )
    snapshot = plugin.build_snapshot()
    assert "inv.example.com" in snapshot
    assert "p4ss" not in snapshot
    assert "xyz" not in snapshot
    assert "user:" not in snapshot
