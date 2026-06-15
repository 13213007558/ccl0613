"""Tests for the handlers.base module."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent
from typing import TYPE_CHECKING

import pytest
from dirty_equals import IsStr
from jinja2.exceptions import TemplateNotFound
from markdown import Markdown

from mkdocstrings import BaseHandler, Highlighter

if TYPE_CHECKING:
    from mkdocstrings import MkdocstringsPlugin


class _FakeHandler(BaseHandler):
    """Minimal handler subclass for testing template path resolution."""

    name = "fake"
    domain = "fake"

    def __init__(
        self,
        *,
        theme: str,
        custom_templates: str | None,
        templates_dir: Path,
        extended_dirs: list[Path] | None = None,
        fallback_theme: str = "",
        mdx: list | None = None,
        mdx_config: dict | None = None,
    ) -> None:
        self._test_templates_dir = templates_dir
        self._test_extended_dirs = extended_dirs or []
        self.fallback_theme = fallback_theme  # type: ignore[assignment]
        super().__init__(
            theme=theme,
            custom_templates=custom_templates,
            mdx=mdx or [],
            mdx_config=mdx_config or {},
        )

    def get_templates_dir(self, handler: str | None = None) -> Path:  # noqa: ARG002
        return self._test_templates_dir

    def get_extended_templates_dirs(self, handler: str) -> list[Path]:  # noqa: ARG002
        return list(self._test_extended_dirs)


def _make_handler(
    tmp_path: Path,
    *,
    theme: str = "material",
    custom_templates: str | None = None,
    fallback_theme: str = "",
    extended_dirs: list[Path] | None = None,
) -> _FakeHandler:
    """Create a _FakeHandler with a real templates directory structure under tmp_path."""
    templates_dir = tmp_path / "handler_templates"
    templates_dir.mkdir(exist_ok=True)
    # Create theme subdirs so get_templates_dir().theme works
    (templates_dir / theme).mkdir(exist_ok=True)
    if fallback_theme and fallback_theme != theme:
        (templates_dir / fallback_theme).mkdir(exist_ok=True)

    return _FakeHandler(
        theme=theme,
        custom_templates=custom_templates,
        templates_dir=templates_dir,
        extended_dirs=extended_dirs,
        fallback_theme=fallback_theme,
    )


class TestGetTemplatePaths:
    """Tests for BaseHandler.get_template_paths()."""

    def test_basic_theme_only(self, tmp_path: Path) -> None:
        """With no custom_templates, no fallback, no extensions: only the handler theme dir."""
        handler = _make_handler(tmp_path, theme="material")
        paths = handler.get_template_paths()
        assert paths == [tmp_path / "handler_templates" / "material"]

    def test_custom_templates_first(self, tmp_path: Path) -> None:
        """custom_templates must have highest priority (position 0)."""
        custom_dir = tmp_path / "my_custom_templates"
        custom_dir.mkdir()
        handler = _make_handler(tmp_path, theme="material", custom_templates=str(custom_dir))
        paths = handler.get_template_paths()
        assert paths[0] == custom_dir / "fake" / "material"
        assert paths[1] == tmp_path / "handler_templates" / "material"

    def test_fallback_theme_after_primary(self, tmp_path: Path) -> None:
        """Fallback theme templates come after the primary theme."""
        handler = _make_handler(tmp_path, theme="material", fallback_theme="mkdocs")
        paths = handler.get_template_paths()
        assert paths == [
            tmp_path / "handler_templates" / "material",
            tmp_path / "handler_templates" / "mkdocs",
        ]

    def test_fallback_theme_ignored_when_same_as_theme(self, tmp_path: Path) -> None:
        """If fallback_theme equals the selected theme, it must not appear twice."""
        handler = _make_handler(tmp_path, theme="material", fallback_theme="material")
        paths = handler.get_template_paths()
        assert paths == [tmp_path / "handler_templates" / "material"]

    def test_extended_templates_after_base(self, tmp_path: Path) -> None:
        """Extended template dirs come after the handler's own templates."""
        ext_dir = tmp_path / "ext_pkg" / "templates"
        ext_dir.mkdir(parents=True)
        (ext_dir / "material").mkdir()
        handler = _make_handler(tmp_path, theme="material", extended_dirs=[ext_dir])
        paths = handler.get_template_paths()
        assert paths == [
            tmp_path / "handler_templates" / "material",
            ext_dir / "material",
        ]

    def test_extended_templates_with_fallback(self, tmp_path: Path) -> None:
        """Extended templates' fallback theme comes last."""
        ext_dir = tmp_path / "ext_pkg" / "templates"
        ext_dir.mkdir(parents=True)
        (ext_dir / "material").mkdir()
        (ext_dir / "mkdocs").mkdir()
        handler = _make_handler(
            tmp_path,
            theme="material",
            fallback_theme="mkdocs",
            extended_dirs=[ext_dir],
        )
        paths = handler.get_template_paths()
        assert paths == [
            tmp_path / "handler_templates" / "material",
            ext_dir / "material",
            tmp_path / "handler_templates" / "mkdocs",
            ext_dir / "mkdocs",
        ]

    def test_full_priority_order(self, tmp_path: Path) -> None:
        """Full combination: custom + base + extended + fallback + extended fallback."""
        custom_dir = tmp_path / "custom"
        custom_dir.mkdir()
        ext1_dir = tmp_path / "ext1" / "templates"
        ext1_dir.mkdir(parents=True)
        (ext1_dir / "material").mkdir()
        (ext1_dir / "mkdocs").mkdir()
        ext2_dir = tmp_path / "ext2" / "templates"
        ext2_dir.mkdir(parents=True)
        (ext2_dir / "material").mkdir()
        (ext2_dir / "mkdocs").mkdir()

        handler = _make_handler(
            tmp_path,
            theme="material",
            custom_templates=str(custom_dir),
            fallback_theme="mkdocs",
            extended_dirs=[ext1_dir, ext2_dir],
        )
        paths = handler.get_template_paths()
        expected = [
            custom_dir / "fake" / "material",        # 1. custom templates
            tmp_path / "handler_templates" / "material",  # 2. handler built-in
            ext1_dir / "material",                     # 3a. extension 1 theme
            ext2_dir / "material",                     # 3b. extension 2 theme
            tmp_path / "handler_templates" / "mkdocs",    # 4. handler fallback
            ext1_dir / "mkdocs",                       # 5a. extension 1 fallback
            ext2_dir / "mkdocs",                       # 5b. extension 2 fallback
        ]
        assert paths == expected

    def test_returns_copy(self, tmp_path: Path) -> None:
        """get_template_paths must return a new list each time (not a mutable reference)."""
        handler = _make_handler(tmp_path, theme="material")
        paths1 = handler.get_template_paths()
        paths2 = handler.get_template_paths()
        assert paths1 == paths2
        assert paths1 is not paths2

    def test_matches_jinja_loader_searchpath(self, tmp_path: Path) -> None:
        """The paths returned must exactly match what the Jinja2 FileSystemLoader uses."""
        custom_dir = tmp_path / "custom"
        custom_dir.mkdir()
        handler = _make_handler(tmp_path, theme="material", custom_templates=str(custom_dir))
        loader_paths = handler.env.loader.searchpath  # type: ignore[union-attr]
        # FileSystemLoader stores searchpath as strings
        assert [str(p) for p in handler.get_template_paths()] == loader_paths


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
