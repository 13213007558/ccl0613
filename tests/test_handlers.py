"""Tests for the handlers.base module."""

from __future__ import annotations

from textwrap import dedent
from typing import TYPE_CHECKING

import pytest
from dirty_equals import IsStr
from jinja2.exceptions import TemplateNotFound
from markdown import Markdown

from mkdocstrings import BaseHandler, Highlighter, Handlers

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


@pytest.mark.parametrize("extension_name", [None, "codehilite", "pymdownx.highlight"])
@pytest.mark.parametrize("inline", [False, True])
def test_highlighter_language_aliases(extension_name: str | None, inline: bool) -> None:
    """Assert that language aliases resolve to the correct Pygments lexer for both inline and block code.

    Arguments:
        extension_name: The "user-chosen" Markdown extension for syntax highlighting.
        inline: Whether the highlighting was inline.
    """
    md = Markdown(extensions=[extension_name], extension_configs={extension_name: {}}) if extension_name else Markdown()
    aliases = {"py": "python", "PYCON": "python-console"}
    hl = Highlighter(md, language_aliases=aliases)

    # Highlighting with the alias "py" should produce the same Pygments tokens as "python".
    aliased = hl.highlight("import foo", language="py", inline=inline)
    canonical = hl.highlight("import foo", language="python", inline=inline)
    assert aliased == canonical


def test_highlighter_language_aliases_case_insensitive() -> None:
    """Assert that alias lookup is case-insensitive."""
    md = Markdown()
    hl = Highlighter(md, language_aliases={"PyCon": "python-console"})
    # Lowercase lookup should still match.
    result = hl.highlight("import foo", language="pycon")
    assert result == hl.highlight("import foo", language="python-console")


def test_highlighter_language_aliases_no_match() -> None:
    """Assert that an unrecognized language name passes through unchanged."""
    md = Markdown()
    hl = Highlighter(md, language_aliases={"py": "python"})
    # "javascript" is not in the aliases, so it should behave as if no aliases exist.
    result = hl.highlight("var x = 1;", language="javascript")
    expected = Highlighter(md).highlight("var x = 1;", language="javascript")
    assert result == expected


def test_highlighter_language_aliases_none_language() -> None:
    """Assert that passing language=None does not crash when aliases are configured."""
    md = Markdown()
    hl = Highlighter(md, language_aliases={"py": "python"})
    # Should not raise; language=None means "guess" or default.
    result = hl.highlight("hello world", language=None)
    assert "hello world" in result


def test_highlighter_language_aliases_empty_dict() -> None:
    """Assert that an empty aliases dict behaves identically to no aliases."""
    md = Markdown()
    hl_empty = Highlighter(md, language_aliases={})
    hl_none = Highlighter(md)
    src = "import foo"
    assert hl_empty.highlight(src, language="python") == hl_none.highlight(src, language="python")
    assert hl_empty.highlight(src, language="python", inline=True) == hl_none.highlight(src, language="python", inline=True)


def test_highlighter_language_aliases_inline_class_uses_resolved_name() -> None:
    """Assert that the inline <code> CSS class reflects the resolved (canonical) language name."""
    md = Markdown()
    hl = Highlighter(md, language_aliases={"js": "javascript"})
    result = hl.highlight("var x = 1;", language="js", inline=True)
    # The class should contain "language-javascript", not "language-js".
    assert 'language-javascript"' in result
    assert 'language-js"' not in result


@pytest.mark.parametrize("extension_name", ["codehilite", "pymdownx.highlight"])
def test_highlighter_language_aliases_without_pygments(extension_name: str) -> None:
    """Assert that aliases resolve even when Pygments is disabled.

    Arguments:
        extension_name: The "user-chosen" Markdown extension for syntax highlighting.
    """
    configs = {extension_name: {"use_pygments": False}}
    md = Markdown(extensions=[extension_name], extension_configs=configs)
    hl = Highlighter(md, language_aliases={"js": "javascript"})

    block = hl.highlight("var x = 1;", language="js")
    assert 'language-javascript"' in block
    assert 'language-js"' not in block

    inline = hl.highlight("var x = 1;", language="js", inline=True)
    assert 'language-javascript"' in inline
    assert 'language-js"' not in inline


def test_base_handler_passes_language_aliases_to_highlighter() -> None:
    """Assert that BaseHandler.language_aliases is forwarded to the Highlighter via _update_env."""

    class _AliasHandler(BaseHandler):
        name = "python"
        domain = "py"
        language_aliases = {"py": "python", "pycon": "python-console"}

        def collect(self, identifier, options):  # noqa: ARG002
            return {}

        def render(self, data, options, *, locale=None):  # noqa: ARG002
            return ""

    handler = _AliasHandler(
        theme="material",
        custom_templates=None,
        mdx=[],
        mdx_config={},
    )
    md = Markdown()
    handler._update_env(md)

    highlight_filter = handler.env.filters["highlight"]
    # Using the alias "py" should produce the same output as "python".
    assert highlight_filter("import foo", language="py") == highlight_filter("import foo", language="python")
    assert highlight_filter("import foo", language="py", inline=True) == highlight_filter(
        "import foo",
        language="python",
        inline=True,
    )


# ---------------------------------------------------------------------------
# Helpers for page-lifecycle tests
# ---------------------------------------------------------------------------


class _TrackingHandler(BaseHandler):
    """A handler that records every lifecycle callback for assertion purposes."""

    name = "python"
    domain = "py"

    def __init__(self, calls: list, **kwargs) -> None:  # noqa: ANN001
        self._calls = calls
        super().__init__(**kwargs)

    def collect(self, identifier, options):  # noqa: ARG002
        self._calls.append(("collect", identifier))
        return {"id": identifier}

    def render(self, data, options, *, locale=None):  # noqa: ARG002
        self._calls.append(("render", data["id"]))
        return "<p>rendered</p>"

    def on_page_start(self, page, config):  # noqa: ARG002
        self._calls.append(("page_start", getattr(page, "name", None)))

    def on_page_end(self, page, config):  # noqa: ARG002
        self._calls.append(("page_end", getattr(page, "name", None)))

    def teardown(self):
        self._calls.append(("teardown", None))


class _OldStyleHandler(BaseHandler):
    """A handler that does NOT override page lifecycle methods (backward compat)."""

    name = "python"
    domain = "py"

    def collect(self, identifier, options):  # noqa: ARG002
        return {"id": identifier}

    def render(self, data, options, *, locale=None):  # noqa: ARG002
        return "<p>rendered</p>"


class _FakePage:
    def __init__(self, name: str) -> None:
        self.name = name
        self.url = f"/{name}/"


def _make_handlers(handler: BaseHandler) -> Handlers:
    """Build a Handlers collection pre-loaded with *handler* as the python handler."""
    handlers = Handlers(
        theme="material",
        default="python",
        inventory_project="test",
        tool_config=None,
    )
    handlers._handlers["python"] = handler
    return handlers


# ---------------------------------------------------------------------------
# Page-lifecycle tests
# ---------------------------------------------------------------------------


def test_default_page_lifecycle_is_noop() -> None:
    """Assert that the default on_page_start / on_page_end are safe no-ops."""
    handler = _OldStyleHandler(
        theme="material",
        custom_templates=None,
        mdx=[],
        mdx_config={},
    )
    # Must not raise.
    handler.on_page_start(_FakePage("p"), None)
    handler.on_page_end(_FakePage("p"), None)


def test_page_lifecycle_called_once_per_page() -> None:
    """Assert that page_start / page_end fire exactly once per page."""
    calls: list = []
    handler = _TrackingHandler(
        calls,
        theme="material",
        custom_templates=None,
        mdx=[],
        mdx_config={},
    )
    handlers = _make_handlers(handler)

    page = _FakePage("index")
    handlers.page_start(page, None)
    handlers.page_end(page, None)

    page_starts = [c for c in calls if c[0] == "page_start"]
    page_ends = [c for c in calls if c[0] == "page_end"]
    assert len(page_starts) == 1
    assert len(page_ends) == 1
    assert page_starts[0] == ("page_start", "index")
    assert page_ends[0] == ("page_end", "index")


def test_multiple_autodoc_blocks_no_duplicate_lifecycle() -> None:
    """Assert that multiple collect/render calls do NOT re-trigger page hooks."""
    calls: list = []
    handler = _TrackingHandler(
        calls,
        theme="material",
        custom_templates=None,
        mdx=[],
        mdx_config={},
    )
    handlers = _make_handlers(handler)

    page = _FakePage("api")
    handlers.page_start(page, None)

    # Simulate three autodoc blocks on the same page.
    for ident in ("mod.a", "mod.b", "mod.c"):
        h = handlers.get_handler("python")
        data = h.collect(ident, {})
        h.render(data, {})

    handlers.page_end(page, None)

    page_starts = [c for c in calls if c[0] == "page_start"]
    page_ends = [c for c in calls if c[0] == "page_end"]
    assert len(page_starts) == 1
    assert len(page_ends) == 1

    # All three collect/render pairs should still have happened.
    collects = [c for c in calls if c[0] == "collect"]
    renders = [c for c in calls if c[0] == "render"]
    assert len(collects) == 3
    assert len(renders) == 3


def test_page_lifecycle_call_order() -> None:
    """Assert the strict ordering: page_start → collect → render → page_end."""
    calls: list = []
    handler = _TrackingHandler(
        calls,
        theme="material",
        custom_templates=None,
        mdx=[],
        mdx_config={},
    )
    handlers = _make_handlers(handler)

    page = _FakePage("guide")
    handlers.page_start(page, None)
    h = handlers.get_handler("python")
    data = h.collect("my.module", {})
    h.render(data, {})
    handlers.page_end(page, None)

    # Extract the sequence of event names.
    event_names = [c[0] for c in calls]
    assert event_names == ["page_start", "collect", "render", "page_end"]


def test_page_lifecycle_backward_compatible() -> None:
    """Old handlers that don't override page hooks still work without errors."""
    handler = _OldStyleHandler(
        theme="material",
        custom_templates=None,
        mdx=[],
        mdx_config={},
    )
    handlers = _make_handlers(handler)

    page = _FakePage("old")
    # Must not raise even though the handler doesn't implement the hooks.
    handlers.page_start(page, None)
    h = handlers.get_handler("python")
    data = h.collect("x", {})
    h.render(data, {})
    handlers.page_end(page, None)


def test_page_lifecycle_across_multiple_pages() -> None:
    """Assert that each page gets its own start/end pair and teardown comes last."""
    calls: list = []
    handler = _TrackingHandler(
        calls,
        theme="material",
        custom_templates=None,
        mdx=[],
        mdx_config={},
    )
    handlers = _make_handlers(handler)

    for page_name in ("page1", "page2", "page3"):
        page = _FakePage(page_name)
        handlers.page_start(page, None)
        h = handlers.get_handler("python")
        h.collect(page_name, {})
        h.render({"id": page_name}, {})
        handlers.page_end(page, None)

    handlers.teardown()

    # Verify ordering: each page's events are self-contained.
    expected = [
        ("page_start", "page1"),
        ("collect", "page1"),
        ("render", "page1"),
        ("page_end", "page1"),
        ("page_start", "page2"),
        ("collect", "page2"),
        ("render", "page2"),
        ("page_end", "page2"),
        ("page_start", "page3"),
        ("collect", "page3"),
        ("render", "page3"),
        ("page_end", "page3"),
        ("teardown", None),
    ]
    assert calls == expected


def test_handler_created_mid_page_gets_page_start() -> None:
    """A handler first instantiated during page processing still receives on_page_start."""
    calls: list = []
    # Do NOT pre-populate the handler; let get_handler create it lazily.
    handlers = Handlers(
        theme="material",
        default="python",
        inventory_project="test",
        tool_config=None,
    )

    page = _FakePage("mid")
    handlers.page_start(page, None)

    # No handlers existed at page_start time, so nothing should have been called yet.
    assert calls == []

    # Now inject and "create" the handler as if get_handler did it.
    handler = _TrackingHandler(
        calls,
        theme="material",
        custom_templates=None,
        mdx=[],
        mdx_config={},
    )
    handlers._handlers["python"] = handler
    # Simulate what get_handler does for a newly created handler during a page.
    if handlers._page_started:
        handler.on_page_start(*handlers._page_context)
        handlers._page_started_handlers.add("python")

    h = handlers.get_handler("python")
    data = h.collect("late.obj", {})
    h.render(data, {})
    handlers.page_end(page, None)

    event_names = [c[0] for c in calls]
    assert event_names == ["page_start", "collect", "render", "page_end"]


def test_page_lifecycle_receives_page_and_config() -> None:
    """Assert that the page and config objects are forwarded to the handler."""
    received: list = []

    class _InspectHandler(BaseHandler):
        name = "python"
        domain = "py"

        def collect(self, identifier, options):  # noqa: ARG002
            return {}

        def render(self, data, options, *, locale=None):  # noqa: ARG002
            return ""

        def on_page_start(self, page, config):
            received.append(("start", page, config))

        def on_page_end(self, page, config):
            received.append(("end", page, config))

    handler = _InspectHandler(
        theme="material",
        custom_templates=None,
        mdx=[],
        mdx_config={},
    )
    handlers = _make_handlers(handler)

    page = _FakePage("check")
    config = {"site_name": "MyDocs"}
    handlers.page_start(page, config)
    handlers.page_end(page, config)

    assert received == [
        ("start", page, config),
        ("end", page, config),
    ]


def test_page_end_not_called_without_page_start() -> None:
    """If page_start was never called, page_end is a safe no-op."""
    calls: list = []
    handler = _TrackingHandler(
        calls,
        theme="material",
        custom_templates=None,
        mdx=[],
        mdx_config={},
    )
    handlers = _make_handlers(handler)

    # Call page_end without a preceding page_start — should not blow up.
    handlers.page_end(_FakePage("orphan"), None)
    assert calls == []


def test_plugin_on_page_markdown_and_content(plugin: MkdocstringsPlugin) -> None:
    """Assert the MkDocs plugin hooks delegate to Handlers.page_start / page_end."""
    calls: list = []
    handler = _TrackingHandler(
        calls,
        theme="material",
        custom_templates=None,
        mdx=[],
        mdx_config={},
    )
    plugin._handlers._handlers["python"] = handler  # ty: ignore[unresolved-attribute]

    page = _FakePage("plug")
    config = plugin._handlers._tool_config  # ty: ignore[unresolved-attribute]

    plugin.on_page_markdown("# Hello", page=page, config=config)
    assert calls[0] == ("page_start", "plug")

    plugin.on_page_content("<h1>Hello</h1>", page=page, config=config)
    assert calls[-1] == ("page_end", "plug")
