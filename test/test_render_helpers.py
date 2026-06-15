from __future__ import annotations

from collections.abc import Mapping

from markupsafe import Markup
import pytest

from pdoc.render_helpers import edit_url
from pdoc.render_helpers import module_candidates
from pdoc.render_helpers import possible_sources
from pdoc.render_helpers import qualify_headings
from pdoc.render_helpers import qualname_candidates
from pdoc.render_helpers import relative_link
from pdoc.render_helpers import section_anchor
from pdoc.render_helpers import split_identifier
from pdoc.render_helpers import split_sections
from pdoc.render_helpers import to_html


@pytest.mark.parametrize(
    "current,target,relative",
    [
        ("foo", "foo", ""),
        ("foo", "bar", "bar.html"),
        ("foo.foo", "foo", "../foo.html"),
        ("foo.foo", "bar", "../bar.html"),
        ("foo.bar", "foo.bar.baz", "bar/baz.html"),
        ("foo.bar.baz", "foo.qux.quux", "../qux/quux.html"),
    ],
)
def test_relative_link(current, target, relative):
    assert relative_link(current, target) == relative


@pytest.mark.parametrize(
    "context,candidates",
    [
        ("", ["qux"]),
        ("foo", ["foo.qux", "qux"]),
        ("foo.bar", ["foo.bar.qux", "foo.qux", "qux"]),
    ],
)
def test_qualname_candidates(context, candidates):
    assert qualname_candidates("qux", context) == candidates


@pytest.mark.parametrize(
    "identifier,current_module,candidates",
    [
        ["foo.bar.baz", "qux", ["qux", "foo", "foo.bar", "foo.bar.baz"]],
        ["foo.bar.baz", "foo.bar", ["foo.bar", "foo", "foo.bar.baz"]],
        ["foo.bar.baz", "foo", ["foo", "foo.bar", "foo.bar.baz"]],
    ],
)
def test_module_candidates(identifier, current_module, candidates):
    assert list(module_candidates(identifier, current_module)) == candidates


@pytest.mark.parametrize(
    "modulename,is_package,mapping,result",
    [
        ["demo", False, {"dem": "abc"}, None],
        [
            "demo",
            False,
            {"demo": "https://github.com/mhils/pdoc/blob/master/test/testdata/demo"},
            "https://github.com/mhils/pdoc/blob/master/test/testdata/demo.py",
        ],
        [
            "demo",
            True,
            {"demo": "https://github.com/mhils/pdoc/blob/master/test/testdata/demo/"},
            "https://github.com/mhils/pdoc/blob/master/test/testdata/demo/__init__.py",
        ],
    ],
)
def test_edit_url(
    modulename: str, is_package: bool, mapping: Mapping[str, str], result: str | None
):
    assert edit_url(modulename, is_package, mapping) == result


@pytest.mark.parametrize(
    "all_modules,fullname,result",
    [
        [["a", "a.b", "c"], "a.b.c.d", ("a.b", "c.d")],
        [["a", "a.b", "c"], "a.c.b.d", ("a", "c.b.d")],
    ],
)
def test_split_identifier(all_modules, fullname, result):
    with pytest.warns(DeprecationWarning):
        assert split_identifier(all_modules, fullname) == result


@pytest.mark.parametrize(
    "all_modules,fullname,result",
    [
        [["a"], "a.B", [("a", "B")]],
        [["a", "a.b"], "a.b", [("a.b", "")]],
        [["a"], "a", [("a", "")]],
        [["a", "a.b"], "a.b.c.d", [("a.b.c", "d"), ("a.b", "c.d")]],
    ],
)
def test_possible_sources(all_modules, fullname, result):
    assert list(possible_sources(all_modules, fullname)) == result


_SECTIONS_MD = (
    "intro text here\n\n"
    "###### Parameters\n\n"
    "- x: the x value\n\n"
    "###### Returns\n\n"
    "the result, see [Parameters](#parameters).\n"
)


@pytest.mark.parametrize(
    "qualname,slug,anchor",
    [
        ("Foo.bar", "parameters", "Foo.bar/parameters"),
        ("Foo", "returns", "Foo/returns"),
        ("", "parameters", "parameters"),
    ],
)
def test_section_anchor(qualname, slug, anchor):
    assert section_anchor(qualname, slug) == anchor


def test_qualify_headings():
    html = to_html(_SECTIONS_MD)
    result = qualify_headings(html, "Foo.bar")
    assert isinstance(result, Markup)
    # heading ids are prefixed with the qualname so they are unique on the page
    assert '<h6 id="Foo.bar/parameters">Parameters</h6>' in result
    assert '<h6 id="Foo.bar/returns">Returns</h6>' in result
    # intra-doc links pointing at a section heading are rewritten to match
    assert 'href="#Foo.bar/parameters"' in result
    assert 'id="parameters"' not in result


def test_qualify_headings_module_noop():
    # the module-level docstring (empty qualname) must be left untouched so that
    # the nav "Contents" TOC keeps working.
    html = to_html(_SECTIONS_MD)
    assert qualify_headings(html, "") == html


def test_qualify_headings_no_headings():
    html = to_html("just a paragraph, no sections")
    assert qualify_headings(html, "Foo.bar") == html


def test_qualify_headings_leaves_other_hrefs():
    # links that do not point at a section heading must be preserved verbatim.
    html = '<h6 id="returns">Returns</h6>\n<p>see <a href="#Other.thing">x</a></p>'
    result = qualify_headings(html, "Foo")
    assert 'id="Foo/returns"' in result
    assert 'href="#Other.thing"' in result


def test_split_sections():
    html = to_html(_SECTIONS_MD)
    intro, sections = split_sections(html, "Foo.bar")
    assert "intro text here" in intro
    # the heading belongs to its own section, not the intro
    assert "Parameters" not in intro
    anchors = [a for a, _, _ in sections]
    headings = [h for _, h, _ in sections]
    assert anchors == ["Foo.bar/parameters", "Foo.bar/returns"]
    assert headings == ["Parameters", "Returns"]
    # each section body starts at its own heading
    assert sections[0][2].startswith('<h6 id="parameters">')
    assert sections[1][2].startswith('<h6 id="returns">')


def test_split_sections_strips_trailing_colon():
    html = '<h6 id="args">Args:</h6>\n<p>body</p>\n'
    intro, sections = split_sections(html, "Foo")
    assert intro == ""
    assert sections[0][0] == "Foo/args"
    assert sections[0][1] == "Args"


def test_split_sections_no_headings():
    html = "<p>just text</p>\n"
    assert split_sections(html, "Foo.bar") == (html, [])


def test_markdown_toc():
    """
    markdown2 has this weird property that it return a str-like object with a hidden `toc_html` attr.

    It's easy to introduce a `.strip()` in there and this gets washed away, so let's test that it works properly.
    """
    assert to_html("#foo\n#bar").toc_html  # type: ignore


def test_mixed_toc():
    """
    markdown2 can handle mixed markdown and HTML headings.

    Let's test that this works as expected.
    """
    expected = [
        "<ul>",
        '  <li><a href="#foo">foo</a></li>',
        '  <li><a href="#bar">bar</a></li>',
        "</ul>",
        "",
    ]
    assert to_html("#foo\n<h1>bar</h1>").toc_html == "\n".join(expected)


@pytest.mark.parametrize(
    "md,html",
    [
        (
            "https://example.com/",
            '<p><a href="https://example.com/">https://example.com/</a></p>\n',
        ),
        (
            "<https://example.com>",
            '<p><a href="https://example.com">https://example.com</a></p>\n',
        ),
        (
            '<a href="https://example.com">link</a>',
            '<p><a href="https://example.com">link</a></p>\n',
        ),
        (
            "[link](https://example.com)",
            '<p><a href="https://example.com">link</a></p>\n',
        ),
        (
            "See the [Python home page ](https://www.python.org) for info.",
            '<p>See the <a href="https://www.python.org">Python home page </a> for info.</p>\n',
        ),
        (
            "See https://www.python.org.",
            '<p>See <a href="https://www.python.org">https://www.python.org</a>.</p>\n',
        ),
        (
            "See **https://www.python.org**.",
            "<p>See <strong>https://www.python.org</strong>.</p>\n",
        ),
    ],
)
def test_markdown_autolink(md, html):
    assert to_html(md) == html
