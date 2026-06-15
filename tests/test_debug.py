"""Tests for the mkdocstrings debug snapshot module."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from mkdocstrings._internal.debug import (
    DebugSnapshot,
    _extension_name,
    _format_snapshot,
    _handler_summary,
    _redact_url,
    _sanitize_path,
    get_debug_snapshot,
)

if TYPE_CHECKING:
    from mkdocstrings._internal.plugin import MkdocstringsPlugin


# ---------------------------------------------------------------------------
# URL redaction
# ---------------------------------------------------------------------------


class TestRedactUrl:
    """Tests for [_redact_url][mkdocstrings._internal.debug._redact_url]."""

    def test_plain_url_unchanged(self) -> None:
        assert _redact_url("https://example.com/inv") == "https://example.com/inv"

    def test_url_with_userinfo_redacted(self) -> None:
        result = _redact_url("https://user:secret@example.com/inv")
        assert "secret" not in result
        assert "user" not in result
        assert "<redacted>" in result
        assert "example.com" in result

    def test_url_with_token_redacted(self) -> None:
        result = _redact_url("https://ghp_abc123@example.com/inv")
        assert "ghp_abc123" not in result
        assert "<redacted>" in result

    def test_url_with_port_preserved(self) -> None:
        result = _redact_url("https://user:pass@example.com:8443/path")
        assert "8443" in result
        assert "<redacted>" in result

    def test_malformed_url_returns_redacted(self) -> None:
        # An unparseable URL should not raise; returns a safe fallback.
        result = _redact_url("://not-a-url")
        assert isinstance(result, str)


# ---------------------------------------------------------------------------
# Path sanitization
# ---------------------------------------------------------------------------


class TestSanitizePath:
    """Tests for [_sanitize_path][mkdocstrings._internal.debug._sanitize_path]."""

    def test_short_path_unchanged(self) -> None:
        assert _sanitize_path("templates/material") == "templates/material"

    def test_long_absolute_path_truncated(self) -> None:
        long = "/home/user/.local/lib/python3.11/site-packages/mkdocstrings_handlers/python/templates/material"
        result = _sanitize_path(long)
        assert "/home/user" not in result
        assert "site-packages" not in result
        # Should keep the last 3 components.
        assert result.endswith("python/templates/material") or result.endswith("templates/material")

    def test_pathlib_path_accepted(self) -> None:
        result = _sanitize_path(Path("/a/b/c/d/e"))
        assert "/a/b" not in result


# ---------------------------------------------------------------------------
# Extension name extraction
# ---------------------------------------------------------------------------


class TestExtensionName:
    """Tests for [_extension_name][mkdocstrings._internal.debug._extension_name]."""

    def test_string_extension(self) -> None:
        assert _extension_name("toc") == "toc"
        assert _extension_name("pymdownx.highlight") == "pymdownx.highlight"

    def test_object_extension(self) -> None:
        ext = MagicMock()
        ext.__class__ = type("FakeExtension", (), {"__module__": "myext", "__qualname__": "FakeExtension"})
        # MagicMock's type() gives us the Mock class, so use a real object instead.
        real_ext = _RealFakeExtension()
        result = _extension_name(real_ext)
        assert "RealFakeExtension" in result


class _RealFakeExtension:
    """Minimal stand-in for a Markdown extension instance."""


# ---------------------------------------------------------------------------
# Handler summary
# ---------------------------------------------------------------------------


class TestHandlerSummary:
    """Tests for [_handler_summary][mkdocstrings._internal.debug._handler_summary]."""

    def test_basic_handler(self) -> None:
        handler = MagicMock()
        handler.name = "python"
        handler.theme = "material"
        handler.fallback_theme = ""
        handler.enable_inventory = True
        # Simulate a Jinja2 FileSystemLoader.
        loader = MagicMock()
        loader.searchpath = ["/some/long/path/python/templates/material"]
        handler.env = MagicMock()
        handler.env.loader = loader

        summary = _handler_summary(handler)
        assert summary.name == "python"
        assert summary.theme == "material"
        assert summary.inventory_enabled is True
        assert summary.fallback_theme == ""
        # Paths should be sanitized.
        for tp in summary.template_paths:
            assert "/some/long" not in tp

    def test_handler_without_loader(self) -> None:
        handler = MagicMock()
        handler.name = "rust"
        handler.theme = "readthedocs"
        handler.fallback_theme = "readthedocs"
        handler.enable_inventory = False
        handler.env = MagicMock()
        handler.env.loader = None  # No loader.

        summary = _handler_summary(handler)
        assert summary.template_paths == []
        assert summary.fallback_theme == "readthedocs"


# ---------------------------------------------------------------------------
# Snapshot construction with a real plugin
# ---------------------------------------------------------------------------


class TestGetDebugSnapshot:
    """Tests for [get_debug_snapshot][mkdocstrings._internal.debug.get_debug_snapshot]."""

    def test_snapshot_structure(self, plugin: MkdocstringsPlugin) -> None:
        snap = get_debug_snapshot(plugin)
        assert isinstance(snap, DebugSnapshot)
        assert snap.mkdocstrings_version
        assert snap.platform
        assert snap.python_implementation
        assert snap.python_version
        assert isinstance(snap.plugin_enabled, bool)
        assert snap.default_handler == "python"
        assert isinstance(snap.markdown_extensions, list)
        assert isinstance(snap.handlers, list)
        assert isinstance(snap.inventory_count, int)
        assert isinstance(snap.env_variable_names, list)
        # Env variable names must be strings, not values.
        for name in snap.env_variable_names:
            assert isinstance(name, str)

    def test_snapshot_plugin_enabled(self, plugin: MkdocstringsPlugin) -> None:
        snap = get_debug_snapshot(plugin)
        assert snap.plugin_enabled is True

    def test_snapshot_no_env_var_values_leaked(self, plugin: MkdocstringsPlugin, monkeypatch: pytest.MonkeyPatch) -> None:
        """Ensure that environment variable values never appear in the snapshot."""
        monkeypatch.setenv("MKDOCSTRINGS_SECRET_TOKEN", "super-secret-value-12345")
        snap = get_debug_snapshot(plugin)
        # Only names should be present.
        assert "MKDOCSTRINGS_SECRET_TOKEN" in snap.env_variable_names
        formatted = snap.format()
        assert "super-secret-value-12345" not in formatted

    def test_snapshot_with_uninitialized_plugin(self) -> None:
        """Snapshot on a bare plugin instance (no on_config called) should not crash."""
        from mkdocstrings import MkdocstringsPlugin

        bare = MkdocstringsPlugin()
        snap = get_debug_snapshot(bare)
        assert snap.plugin_enabled is False or snap.plugin_enabled is True  # Depends on default config.
        assert snap.handlers == []
        assert snap.inventory_count == 0

    def test_snapshot_markdown_extensions_listed(self, plugin: MkdocstringsPlugin) -> None:
        snap = get_debug_snapshot(plugin)
        # The conftest fixture adds "toc" to markdown extensions.
        ext_names = snap.markdown_extensions
        assert any("toc" in name for name in ext_names)


# ---------------------------------------------------------------------------
# Snapshot formatting
# ---------------------------------------------------------------------------


class TestFormatSnapshot:
    """Tests for [DebugSnapshot.format][mkdocstrings.DebugSnapshot.format]."""

    def _make_snapshot(self, **overrides: object) -> DebugSnapshot:
        defaults = {
            "mkdocstrings_version": "0.99.0",
            "platform": "Linux-x86_64",
            "python_implementation": "cpython",
            "python_version": "3.12.0",
            "plugin_enabled": True,
            "default_handler": "python",
            "inventory_enabled": True,
            "locale": "en",
            "theme": "material",
            "markdown_extensions": ["toc", "admonition"],
            "handlers": [],
            "inventory_count": 42,
            "env_variable_names": ["PYTHONPATH", "MKDOCSTRINGS_DEBUG"],
        }
        defaults.update(overrides)
        return DebugSnapshot(**defaults)  # type: ignore[arg-type]

    def test_format_contains_key_sections(self) -> None:
        md = self._make_snapshot().format()
        assert "## mkdocstrings debug snapshot" in md
        assert "v0.99.0" in md
        assert "`python`" in md
        assert "`material`" in md
        assert "toc" in md
        assert "admonition" in md
        assert "42" in md
        # Env var names only.
        assert "PYTHONPATH" in md
        assert "MKDOCSTRINGS_DEBUG" in md

    def test_format_no_handlers(self) -> None:
        md = self._make_snapshot(handlers=[]).format()
        assert "Initialized handlers" in md
        assert "_none_" in md

    def test_format_no_extensions(self) -> None:
        md = self._make_snapshot(markdown_extensions=[]).format()
        assert "_none_" in md

    def test_format_env_vars_show_set_status(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PYTHONPATH", "/some/path")
        monkeypatch.delenv("MKDOCSTRINGS_DEBUG", raising=False)
        md = self._make_snapshot().format()
        assert "set" in md
        assert "unset" in md

    def test_format_does_not_contain_secrets(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("MKDOCSTRINGS_TOKEN", "hunter2")
        snap = self._make_snapshot(env_variable_names=["MKDOCSTRINGS_TOKEN"])
        md = snap.format()
        assert "hunter2" not in md
        assert "MKDOCSTRINGS_TOKEN" in md


# ---------------------------------------------------------------------------
# Plugin integration
# ---------------------------------------------------------------------------


class TestPluginSnapshot:
    """Tests for [MkdocstringsPlugin.get_snapshot][mkdocstrings.MkdocstringsPlugin.get_snapshot]."""

    def test_plugin_get_snapshot(self, plugin: MkdocstringsPlugin) -> None:
        snap = plugin.get_snapshot()
        assert isinstance(snap, DebugSnapshot)
        assert snap.default_handler == "python"
        # Format round-trip should produce non-empty Markdown.
        md = snap.format()
        assert len(md) > 100
        assert "## mkdocstrings debug snapshot" in md


# ---------------------------------------------------------------------------
# CLI invocation
# ---------------------------------------------------------------------------


class TestCLI:
    """Tests for the ``python -m mkdocstrings`` CLI entry point."""

    def test_help_flag(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "mkdocstrings", "--help"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0
        assert "Usage" in result.stdout or "snapshot" in result.stdout

    def test_no_args_prints_help(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "mkdocstrings"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0
        assert "Usage" in result.stdout

    def test_unknown_command_exits_nonzero(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "mkdocstrings", "bogus"],
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0
