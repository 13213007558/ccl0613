"""Tests for the handlers.base module."""

from __future__ import annotations

from textwrap import dedent
from typing import TYPE_CHECKING

import pytest
from dirty_equals import IsStr
from jinja2.exceptions import TemplateNotFound
from markdown import Markdown

from mkdocstrings import Highlighter

if TYPE_CHECKING:
    from pathlib import Path

    from mkdocstrings import MkdocstringsPlugin


@pytest.mark.parametrize("extension_name", ["codehilite", "pymdownx.highlight"])
def test_highlighter_without_pygments(extension_name: str) -> None:
    """Assert that it's possible to disable Pygments highlighting.

    Arguments:
        extension_name: The "user-chosen" Markdown extension for syntax highlighting.
    """
    configs = {extension_name: {"use_pygments": False, "css_class": "hiiii"}}
    md = Markdown(extensions=[extension_name], extension_configs=configs)
    hl = Highlighter(md)
    assert (
        hl.highlight("import foo", language="python")
        == '<pre class="hiiii"><code class="language-python">import foo</code></pre>'
    )
    assert (
        hl.highlight("import foo", language="python", inline=True)
        == f'<code class="{"" if extension_name == "codehilite" else "hiiii"} language-python">import foo</code>'
    )


@pytest.mark.parametrize("extension_name", [None, "codehilite", "pymdownx.highlight"])
@pytest.mark.parametrize("inline", [False, True])
def test_highlighter_basic(extension_name: str | None, inline: bool) -> None:
    """Assert that Pygments syntax highlighting works.

    Arguments:
        extension_name: The "user-chosen" Markdown extension for syntax highlighting.
        inline: Whether the highlighting was inline.
    """
    md = Markdown(extensions=[extension_name], extension_configs={extension_name: {}}) if extension_name else Markdown()
    hl = Highlighter(md)

    actual = hl.highlight("import foo", language="python", inline=inline)
    assert "import" in actual
    assert "import foo" not in actual  # Highlighting has split it up.


def test_extended_templates(tmp_path: Path, plugin: MkdocstringsPlugin) -> None:
    """Test the extended templates functionality.

    Parameters:
        tmp_path: Temporary folder.
        plugin: Instance of our plugin.
    """
    handler = plugin._handlers.get_handler("python")  # ty: ignore[unresolved-attribute]

    # monkeypatch Jinja env search path
    search_paths = [
        base_theme := tmp_path / "base_theme",
        base_fallback_theme := tmp_path / "base_fallback_theme",
        extended_theme := tmp_path / "extended_theme",
        extended_fallback_theme := tmp_path / "extended_fallback_theme",
    ]
    handler.env.loader.searchpath = search_paths  # ty: ignore[invalid-assignment]

    # assert "new" template is not found
    with pytest.raises(expected_exception=TemplateNotFound):
        handler.env.get_template("new.html")

    # check precedence: base theme, base fallback theme, extended theme, extended fallback theme
    # start with last one and go back up
    handler.env.cache = None

    extended_fallback_theme.mkdir()
    extended_fallback_theme.joinpath("new.html").write_text("extended fallback new")
    assert handler.env.get_template("new.html").render() == "extended fallback new"

    extended_theme.mkdir()
    extended_theme.joinpath("new.html").write_text("extended new")
    assert handler.env.get_template("new.html").render() == "extended new"

    base_fallback_theme.mkdir()
    base_fallback_theme.joinpath("new.html").write_text("base fallback new")
    assert handler.env.get_template("new.html").render() == "base fallback new"

    base_theme.mkdir()
    base_theme.joinpath("new.html").write_text("base new")
    assert handler.env.get_template("new.html").render() == "base new"


@pytest.mark.parametrize(
    "ext_markdown",
    [{"markdown_extensions": [{"toc": {"permalink": True}}]}],
    indirect=["ext_markdown"],
)
def test_nested_autodoc(ext_markdown: Markdown) -> None:
    """Assert that nested autodocs render well and do not mess up the TOC."""
    output = ext_markdown.convert(
        dedent(
            """
            # ::: tests.fixtures.nesting.Class
                options:
                    members: false
                    show_root_heading: true
            """,
        ),
    )
    assert 'id="tests.fixtures.nesting.Class"' in output
    assert 'id="tests.fixtures.nesting.Class.method"' in output
    assert ext_markdown.toc_tokens == [  # ty: ignore[unresolved-attribute]
        {
            "level": 1,
            "id": "tests.fixtures.nesting.Class",
            "html": IsStr(),
            "name": "Class",
            "data-toc-label": "Class",
            "children": [
                {
                    "level": 2,
                    "id": "tests.fixtures.nesting.Class.method",
                    "html": IsStr(),
                    "name": "method",
                    "data-toc-label": "method",
                    "children": [],
                },
            ],
        },
    ]


# ---------------------------------------------------------------------------
# Tests for the `format_toc_label` Jinja filter and the `_TocLabelMarkup`
# wrapper that carries the short label from the filter to `do_heading`.
# ---------------------------------------------------------------------------


def test_format_toc_label_basic() -> None:
    """Assert that `format_toc_label` wraps content and carries the label."""
    from markupsafe import Markup

    from mkdocstrings._internal.handlers.base import _TocLabelMarkup, format_toc_label

    content = Markup("<b>MyClass</b>(param: int)")
    result = format_toc_label(content, "MyClass")
    assert isinstance(result, Markup)
    assert isinstance(result, _TocLabelMarkup)
    assert str(result) == "<b>MyClass</b>(param: int)"
    assert result._toc_label == "MyClass"  # type: ignore[attr-defined]


def test_format_toc_label_plain_string() -> None:
    """Assert that `format_toc_label` converts plain strings to Markup."""
    from markupsafe import Markup

    from mkdocstrings._internal.handlers.base import _TocLabelMarkup, format_toc_label

    result = format_toc_label("plain text", "short")
    assert isinstance(result, Markup)
    assert isinstance(result, _TocLabelMarkup)
    assert str(result) == "plain text"
    assert result._toc_label == "short"  # type: ignore[attr-defined]


def test_format_toc_label_preserves_markup_input() -> None:
    """Assert that `format_toc_label` preserves an existing Markup instance."""
    from markupsafe import Markup

    from mkdocstrings._internal.handlers.base import format_toc_label

    original = Markup("<code>Foo</code>")
    result = format_toc_label(original, "Foo")
    # The original Markup content must not be double-escaped.
    assert "<code>Foo</code>" in str(result)
    assert "&lt;" not in str(result)


def test_format_toc_label_does_not_affect_plain_markup() -> None:
    """Assert that plain Markup (without the filter) is not a _TocLabelMarkup."""
    from markupsafe import Markup

    from mkdocstrings._internal.handlers.base import _TocLabelMarkup

    plain = Markup("<b>Foo</b>")
    assert not isinstance(plain, _TocLabelMarkup)


@pytest.mark.parametrize(
    "ext_markdown",
    [{"markdown_extensions": [{"toc": {"permalink": True}}]}],
    indirect=["ext_markdown"],
)
def test_do_heading_with_toc_label_markup(plugin: MkdocstringsPlugin, ext_markdown: Markdown) -> None:
    """Assert that `do_heading` picks up the label from `_TocLabelMarkup` content."""
    from mkdocstrings._internal.handlers.base import format_toc_label

    handler = plugin._handlers.get_handler("python")  # ty: ignore[unresolved-attribute]
    handler._update_env(ext_markdown, config=plugin._handlers._tool_config)

    content = format_toc_label("<b>MyClass</b>(param: int)", "MyClass")
    result = handler.do_heading(content, 2, id="test-id")

    # The heading HTML must contain the full content (not the short label).
    assert "<b>MyClass</b>(param: int)" in str(result)

    # The heading stub must carry the short label as data-toc-label.
    headings = handler.get_headings()
    assert len(headings) >= 1
    heading = headings[0]
    assert heading.attrib["data-toc-label"] == "MyClass"


@pytest.mark.parametrize(
    "ext_markdown",
    [{"markdown_extensions": [{"toc": {"permalink": True}}]}],
    indirect=["ext_markdown"],
)
def test_do_heading_explicit_toc_label_takes_precedence(
    plugin: MkdocstringsPlugin,
    ext_markdown: Markdown,
) -> None:
    """Assert that an explicit `toc_label` argument wins over the filter marker."""
    from mkdocstrings._internal.handlers.base import format_toc_label

    handler = plugin._handlers.get_handler("python")  # ty: ignore[unresolved-attribute]
    handler._update_env(ext_markdown, config=plugin._handlers._tool_config)

    # The filter says "FilterLabel", but the explicit kwarg says "ExplicitLabel".
    content = format_toc_label("Full Content", "FilterLabel")
    handler.do_heading(content, 2, id="test-id", toc_label="ExplicitLabel")

    headings = handler.get_headings()
    assert headings[0].attrib["data-toc-label"] == "ExplicitLabel"


@pytest.mark.parametrize(
    "ext_markdown",
    [{"markdown_extensions": [{"toc": {"permalink": True}}]}],
    indirect=["ext_markdown"],
)
def test_do_heading_plain_markup_still_works(plugin: MkdocstringsPlugin, ext_markdown: Markdown) -> None:
    """Assert backward compatibility: plain Markup content still gets unescaped for TOC."""
    from markupsafe import Markup

    handler = plugin._handlers.get_handler("python")  # ty: ignore[unresolved-attribute]
    handler._update_env(ext_markdown, config=plugin._handlers._tool_config)

    # Plain Markup without the filter → toc_label should be the unescaped text.
    content = Markup("<b>Foo</b>")
    handler.do_heading(content, 2, id="test-id")

    headings = handler.get_headings()
    assert headings[0].attrib["data-toc-label"] == "<b>Foo</b>"


@pytest.mark.parametrize(
    "ext_markdown",
    [{"markdown_extensions": [{"toc": {"permalink": True}}]}],
    indirect=["ext_markdown"],
)
def test_do_heading_toc_label_markup_html_not_double_escaped(
    plugin: MkdocstringsPlugin,
    ext_markdown: Markdown,
) -> None:
    """Assert that HTML in `_TocLabelMarkup` content is not double-escaped in the heading."""
    from mkdocstrings._internal.handlers.base import format_toc_label

    handler = plugin._handlers.get_handler("python")  # ty: ignore[unresolved-attribute]
    handler._update_env(ext_markdown, config=plugin._handlers._tool_config)

    content = format_toc_label('<span class="sig">Foo</span>(x: &amp;)', "Foo")
    result = handler.do_heading(content, 2, id="test-id")
    html = str(result)

    # The HTML content must appear as-is inside the heading, not double-escaped.
    assert '<span class="sig">Foo</span>' in html
    assert "&amp;amp;" not in html


@pytest.mark.parametrize(
    "ext_markdown",
    [{"markdown_extensions": [{"toc": {"permalink": True}}]}],
    indirect=["ext_markdown"],
)
def test_do_heading_toc_label_markup_with_permalink(
    plugin: MkdocstringsPlugin,
    ext_markdown: Markdown,
) -> None:
    """Assert that permalinks are still added when using `_TocLabelMarkup` content.

    This test exercises the full rendering pipeline to ensure the inner
    Markdown's toc extension has the permalink setting configured.
    """
    from mkdocstrings._internal.handlers.base import format_toc_label

    handler = plugin._handlers.get_handler("python")  # ty: ignore[unresolved-attribute]
    handler._update_env(ext_markdown, config=plugin._handlers._tool_config)

    content = format_toc_label("<b>Foo</b>(x)", "Foo")
    result = handler.do_heading(content, 2, id="test-id")
    html = str(result)

    # The toc label must be the short label regardless of permalink config.
    headings = handler.get_headings()
    assert headings[0].attrib["data-toc-label"] == "Foo"

    # If the inner Markdown has permalinks enabled, they must appear in the output.
    inner_toc = handler.md.treeprocessors["toc"] if "toc" in handler.md.treeprocessors else None
    if inner_toc and inner_toc.use_permalinks:
        assert inner_toc.permalink_class in html


@pytest.mark.parametrize(
    "ext_markdown",
    [{"markdown_extensions": [{"toc": {"permalink": True}}]}],
    indirect=["ext_markdown"],
)
def test_do_heading_toc_label_markup_inventory_registration(
    plugin: MkdocstringsPlugin,
    ext_markdown: Markdown,
) -> None:
    """Assert that inventory-relevant attributes (data-role) are preserved with the filter."""
    from mkdocstrings._internal.handlers.base import format_toc_label

    handler = plugin._handlers.get_handler("python")  # ty: ignore[unresolved-attribute]
    handler._update_env(ext_markdown, config=plugin._handlers._tool_config)

    content = format_toc_label("<b>MyFunc</b>(a, b)", "MyFunc")
    handler.do_heading(content, 2, id="test-id", role="function")

    headings = handler.get_headings()
    heading = headings[0]
    # data-role must be preserved for inventory registration.
    assert heading.attrib["data-role"] == "function"
    # data-toc-label should be the short label.
    assert heading.attrib["data-toc-label"] == "MyFunc"
    # heading.text is used for autorefs tooltips and should contain the full content.
    assert "<b>MyFunc</b>(a, b)" in (heading.text or "")


@pytest.mark.parametrize(
    "ext_markdown",
    [{"markdown_extensions": [{"toc": {"permalink": True}}]}],
    indirect=["ext_markdown"],
)
def test_do_heading_toc_label_markup_skip_inventory(
    plugin: MkdocstringsPlugin,
    ext_markdown: Markdown,
) -> None:
    """Assert that skip_inventory still works when using `_TocLabelMarkup` content."""
    from mkdocstrings._internal.handlers.base import format_toc_label

    handler = plugin._handlers.get_handler("python")  # ty: ignore[unresolved-attribute]
    handler._update_env(ext_markdown, config=plugin._handlers._tool_config)

    content = format_toc_label("Full", "Short")
    handler.do_heading(content, 2, id="test-id", skip_inventory=True)

    headings = handler.get_headings()
    assert "data-skip-inventory" in headings[0].attrib


@pytest.mark.parametrize(
    "ext_markdown",
    [{"markdown_extensions": [{"toc": {"permalink": True}}]}],
    indirect=["ext_markdown"],
)
def test_do_heading_toc_label_markup_hidden_heading(
    plugin: MkdocstringsPlugin,
    ext_markdown: Markdown,
) -> None:
    """Assert that hidden headings with `_TocLabelMarkup` content produce the anchor only."""
    from mkdocstrings._internal.handlers.base import format_toc_label

    handler = plugin._handlers.get_handler("python")  # ty: ignore[unresolved-attribute]
    handler._update_env(ext_markdown, config=plugin._handlers._tool_config)

    content = format_toc_label("<b>Hidden</b>", "Hidden")
    result = handler.do_heading(content, 2, id="hidden-id", hidden=True)

    # Hidden headings produce just an anchor, no heading tag.
    assert '<a id="hidden-id">' in str(result)
    assert "<h2" not in str(result)

    # The data-toc-label should still be set on the heading stub.
    headings = handler.get_headings()
    assert headings[0].attrib["data-toc-label"] == "Hidden"
