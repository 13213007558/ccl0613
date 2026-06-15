"""Configuration for the pytest test suite."""

from __future__ import annotations

import copy
from collections import ChainMap
from typing import TYPE_CHECKING, Any

import pytest
from markdown.core import Markdown
from mkdocs.config.defaults import MkDocsConfig

from tests.helpers import _AutodocHelper

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from mkdocs import config

    from mkdocstrings._internal.plugin import MkdocstringsPlugin


@pytest.fixture(name="mkdocs_conf")
def fixture_mkdocs_conf(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[config.Config]:
    """Yield a MkDocs configuration object."""
    conf = MkDocsConfig()

    # Walk up the request chain looking for indirect parametrize data.
    # We search for the *first* request that carries a ``param`` attribute
    # rather than walking to the top, because class-scoped parametrization
    # places the param at an intermediate level that would otherwise be
    # skipped by a "walk to top" strategy.
    param: dict[str, Any] = {}
    r: pytest.FixtureRequest = request  # ty: ignore[invalid-assignment]
    while True:
        if hasattr(r, "param"):
            param = r.param  # ty: ignore[invalid-assignment]
            break
        if not hasattr(r, "_parent_request"):
            break
        r = r._parent_request  # ty: ignore[invalid-assignment]

    conf_dict = {
        "site_name": "foo",
        "site_url": "https://example.org/",
        "site_dir": str(tmp_path),
        "plugins": [{"mkdocstrings": {"default_handler": "python"}}],
        # Deep-copy parametrize data: MkDocs' MarkdownExtensions validator calls
        # dict.popitem(), which would otherwise mutate the shared param dict and
        # break subsequent tests using the same parametrized value.
        **copy.deepcopy(param),
    }
    # Re-create it manually as a workaround for https://github.com/mkdocs/mkdocs/issues/2289
    mdx_configs: dict[str, Any] = dict(ChainMap(*conf_dict.get("markdown_extensions", [])))  # ty: ignore[invalid-argument-type,invalid-assignment]

    conf.load_dict(conf_dict)
    assert conf.validate() == ([], [])

    conf["mdx_configs"] = mdx_configs
    conf["markdown_extensions"].insert(0, "toc")  # Guaranteed to be added by MkDocs.

    conf = conf["plugins"]["mkdocstrings"].on_config(conf)
    conf = conf["plugins"]["autorefs"].on_config(conf)
    yield conf
    conf["plugins"]["mkdocstrings"].on_post_build(conf)


@pytest.fixture(name="plugin")
def fixture_plugin(mkdocs_conf: config.Config) -> MkdocstringsPlugin:
    """Return a plugin instance."""
    return mkdocs_conf["plugins"]["mkdocstrings"]


@pytest.fixture(name="ext_markdown")
def fixture_ext_markdown(mkdocs_conf: MkDocsConfig) -> Markdown:
    """Return a Markdown instance with MkdocstringsExtension."""
    return Markdown(extensions=mkdocs_conf["markdown_extensions"], extension_configs=mkdocs_conf["mdx_configs"])


@pytest.fixture(name="autodoc")
def fixture_autodoc(ext_markdown: Markdown) -> _AutodocHelper:
    """Return an :class:`_AutodocHelper` wrapping *ext_markdown*.

    Provides convenience methods for converting autodoc instructions
    and asserting on HTML output, TOC tokens, and autorefs registration.

    When extra Markdown extensions are needed, parametrize ``ext_markdown``
    indirectly as usual and use both fixtures together::

        @pytest.mark.parametrize(
            "ext_markdown",
            [{"markdown_extensions": [{"footnotes": {}}]}],
            indirect=["ext_markdown"],
        )
        def test_something(autodoc):
            output = autodoc.render("tests.fixtures.something")
            autodoc.assert_html_contains(output, "expected")
    """
    return _AutodocHelper(ext_markdown)
