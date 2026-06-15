"""Tests for the mkdocstrings plugin."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from mkdocs.commands.build import build
from mkdocs.config import load_config

from mkdocstrings import MkdocstringsPlugin
from mkdocstrings._internal.handlers.base import BaseHandler

if TYPE_CHECKING:
    from pathlib import Path


def test_disabling_plugin(tmp_path: Path) -> None:
    """Test disabling plugin."""
    docs_dir = tmp_path / "docs"
    site_dir = tmp_path / "site"
    docs_dir.mkdir()
    site_dir.mkdir()
    docs_dir.joinpath("index.md").write_text("::: mkdocstrings")
    config_file = tmp_path / "mkdocs.yml"
    config_file.write_text(
        """
        site_name: Test
        theme: mkdocs
        plugins:
        - mkdocstrings:
            enabled: false
        """,
    )

    mkdocs_config = load_config(str(config_file))
    mkdocs_config["docs_dir"] = str(docs_dir)
    mkdocs_config["site_dir"] = str(site_dir)
    mkdocs_config["plugins"].run_event("startup", command="build", dirty=False)
    try:
        build(mkdocs_config)
    finally:
        mkdocs_config["plugins"].run_event("shutdown")

    # make sure the instruction was not processed
    assert "::: mkdocstrings" in site_dir.joinpath("index.html").read_text(encoding="utf8")


def test_plugin_default_config(tmp_path: Path) -> None:
    """Test default config options are set for Plugin."""
    config_file_path = tmp_path / "mkdocs.yml"
    plugin = MkdocstringsPlugin()
    errors, warnings = plugin.load_config({}, config_file_path=str(config_file_path))
    assert errors == []
    assert warnings == []
    assert plugin.config == {
        "handlers": {},
        "default_handler": "python",
        "custom_templates": None,
        "enable_inventory": None,
        "enabled": True,
        "locale": None,
    }


def test_plugin_config_custom_templates(tmp_path: Path) -> None:
    """Test custom_templates option is relative to config file."""
    config_file_path = tmp_path / "mkdocs.yml"
    options = {"custom_templates": "docs/templates"}
    template_dir = tmp_path / options["custom_templates"]
    # Path must exist or config validation will fail.
    template_dir.mkdir(parents=True)
    plugin = MkdocstringsPlugin()
    errors, warnings = plugin.load_config(options, config_file_path=str(config_file_path))
    assert errors == []
    assert warnings == []
    assert plugin.config == {
        "handlers": {},
        "default_handler": "python",
        "custom_templates": str(template_dir),
        "enable_inventory": None,
        "enabled": True,
        "locale": None,
    }


# ---------------------------------------------------------------------------
# Backlinks placeholder robustness tests
# ---------------------------------------------------------------------------


def _make_plugin_with_mock_handler(
    plugin: MkdocstringsPlugin,
    *,
    handler_name: str = "python",
    render_return: str = "<ul>backlinks</ul>",
    backlinks: dict | None = None,
) -> MkdocstringsPlugin:
    """Wire a mock handler into an existing plugin for backlinks testing.

    Arguments:
        plugin: A real plugin instance (from the ``plugin`` fixture).
        handler_name: The handler name the placeholder tag will reference.
        render_return: The string the mocked ``render_backlinks`` should return.
        backlinks: The mapping that ``get_backlinks`` should return.  When
            ``None``, a non-empty mapping is used so that rendering is invoked.

    Returns:
        The same *plugin*, mutated in-place, for chaining convenience.
    """
    mock_handler = MagicMock()
    # Make the isinstance / __func__ check pass: pretend the handler *does*
    # override render_backlinks (i.e. it is NOT the base no-op).
    mock_handler.render_backlinks = MagicMock(return_value=render_return)
    mock_handler.render_backlinks.__func__ = mock_handler.render_backlinks  # not BaseHandler.render_backlinks
    mock_handler.get_aliases.return_value = ()

    mock_handlers = MagicMock()
    mock_handlers.get_handler.return_value = mock_handler
    mock_handlers._locale = "en"
    plugin._handlers = mock_handlers  # noqa: SLF001

    mock_autorefs = MagicMock()
    mock_autorefs.get_backlinks.return_value = (
        {"foo": [MagicMock()]} if backlinks is None else backlinks
    )
    plugin._autorefs = mock_autorefs  # noqa: SLF001

    return plugin


@pytest.mark.parametrize(
    "tag",
    [
        # Standard double quotes, standard order, self-closing.
        '<backlinks identifier="foo" handler="python" />',
        # Single quotes.
        "<backlinks identifier='foo' handler='python' />",
        # Reversed attribute order.
        '<backlinks handler="python" identifier="foo" />',
        # No whitespace before self-closing slash.
        '<backlinks identifier="foo" handler="python"/>',
        # Extra whitespace between attributes.
        '<backlinks   identifier="foo"   handler="python"   />',
        # Newlines between attributes.
        '<backlinks\n  identifier="foo"\n  handler="python"\n/>',
        # Non-self-closing tag (plain >).
        '<backlinks identifier="foo" handler="python">',
        # Mixed quote styles (one single, one double).
        """<backlinks identifier='foo' handler="python" />""",
    ],
    ids=[
        "double-quotes-standard-order",
        "single-quotes",
        "reversed-attribute-order",
        "no-space-before-slash",
        "extra-whitespace",
        "newlines-between-attributes",
        "non-self-closing",
        "mixed-quote-styles",
    ],
)
def test_apply_backlinks_handles_various_tag_formats(plugin: MkdocstringsPlugin, tag: str) -> None:
    """Every supported attribute serialisation must be replaced, not leaked."""
    _make_plugin_with_mock_handler(plugin)

    content = f"<p>Some content</p>\n{tag}\n<p>More content</p>"
    result = plugin._apply_backlinks_to_content(content, "/page/")  # noqa: SLF001

    assert "<backlinks" not in result, f"Raw placeholder tag leaked into output: {result!r}"
    assert "<ul>backlinks</ul>" in result
    assert "<p>Some content</p>" in result
    assert "<p>More content</p>" in result


def test_apply_backlinks_handler_does_not_override_render(plugin: MkdocstringsPlugin) -> None:
    """When the handler inherits ``BaseHandler.render_backlinks`` (no-op), the
    placeholder must be replaced with an empty string."""
    # Build a handler whose render_backlinks.__func__ IS BaseHandler.render_backlinks.
    class NoOpHandler(BaseHandler):
        ...

    mock_handler = NoOpHandler.__new__(NoOpHandler)

    mock_handlers = MagicMock()
    mock_handlers.get_handler.return_value = mock_handler
    plugin._handlers = mock_handlers  # noqa: SLF001

    mock_autorefs = MagicMock()
    plugin._autorefs = mock_autorefs  # noqa: SLF001

    tag = '<backlinks identifier="foo" handler="python" />'
    result = plugin._apply_backlinks_to_content(tag, "/page/")  # noqa: SLF001

    assert result == ""
    mock_autorefs.get_backlinks.assert_not_called()


def test_apply_backlinks_no_backlinks_returns_empty(plugin: MkdocstringsPlugin) -> None:
    """When no backlinks exist for the identifier, output must be empty."""
    _make_plugin_with_mock_handler(plugin, backlinks={})

    tag = '<backlinks identifier="foo" handler="python" />'
    result = plugin._apply_backlinks_to_content(tag, "/page/")  # noqa: SLF001

    assert result == ""


def test_apply_backlinks_no_tag_leaves_content_unchanged(plugin: MkdocstringsPlugin) -> None:
    """Content without any ``<backlinks>`` tag must pass through unmodified."""
    _make_plugin_with_mock_handler(plugin)

    content = "<p>No backlinks here</p>"
    result = plugin._apply_backlinks_to_content(content, "/page/")  # noqa: SLF001

    assert result == content
