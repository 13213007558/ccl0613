"""Tests that exercise the reusable test helpers from ``tests/helpers.py``.

Every test in this module uses the ``autodoc`` fixture (an :class:`_AutodocHelper`
wrapping the standard ``ext_markdown``).  The goal is to prove that the helper
can express real assertions about HTML output, TOC tokens, and autorefs
registration — replacing the ad-hoc boilerplate previously duplicated across
test files.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.helpers import _AutodocHelper, assert_contains_in_order, find_toc_entry

if TYPE_CHECKING:
    pass


# ---------------------------------------------------------------------------
# autodoc_instruction builder
# ---------------------------------------------------------------------------


class TestAutodocInstruction:
    """Verify the static instruction builder produces correct Markdown."""

    def test_bare_identifier(self) -> None:
        assert _AutodocHelper.autodoc_instruction("some.module") == "::: some.module"

    def test_with_boolean_options(self) -> None:
        result = _AutodocHelper.autodoc_instruction("mod", show_root_heading=True, members=False)
        assert "show_root_heading: true" in result
        assert "members: false" in result

    def test_with_list_option(self) -> None:
        result = _AutodocHelper.autodoc_instruction("mod", members=["foo", "bar"])
        assert "members:" in result
        assert "- foo" in result
        assert "- bar" in result


# ---------------------------------------------------------------------------
# HTML output assertions
# ---------------------------------------------------------------------------


class TestHtmlAssertions:
    """Prove that HTML assertion helpers catch real problems and pass valid ones."""

    def test_render_and_contains(self, autodoc: _AutodocHelper) -> None:
        """``render()`` shortcut + ``assert_html_contains`` / ``assert_html_not_contains``."""
        output = autodoc.render("tests.fixtures.headings", show_root_heading=True)

        autodoc.assert_html_contains(output, ">Foo</h3>", ">Bar</h5>", ">Baz</h6>")
        autodoc.assert_html_not_contains(output, ":::")

    def test_html_matches_regex(self, autodoc: _AutodocHelper) -> None:
        """``assert_html_matches`` works with regex patterns."""
        output = autodoc.render("tests.fixtures.cross_reference")

        match = autodoc.assert_html_matches(output, r"Link to <.*something\.Else.*>something\.Else<.*>\.")
        assert "something.Else" in match.group()

    def test_html_contains_failure_message(self, autodoc: _AutodocHelper) -> None:
        """Missing fragment produces a readable error."""
        output = autodoc.render("tests.fixtures.headings", show_root_heading=True)

        with pytest.raises(AssertionError, match="Expected fragment not found"):
            autodoc.assert_html_contains(output, ">NONEXISTENT<")

    def test_html_not_contains_failure_message(self, autodoc: _AutodocHelper) -> None:
        """Unexpected fragment produces a readable error."""
        output = autodoc.render("tests.fixtures.headings", show_root_heading=True)

        with pytest.raises(AssertionError, match="Unexpected fragment found"):
            autodoc.assert_html_not_contains(output, ">Foo</h3>")

    def test_html_escaping_in_heading(self, autodoc: _AutodocHelper) -> None:
        """HTML tokens inside default parameter values are escaped, not double-escaped."""
        output = autodoc.render("tests.fixtures.html_tokens")

        autodoc.assert_html_contains(output, "&#39;&lt;")
        autodoc.assert_html_not_contains(output, "&amp;")

    def test_html_escaping_in_annotation(self, autodoc: _AutodocHelper) -> None:
        """String annotations containing HTML entities are not double-escaped."""
        output = autodoc.render("tests.fixtures.string_annotation.Foo")

        autodoc.assert_html_contains(output, ";hi&")
        autodoc.assert_html_not_contains(output, "&amp;")


# ---------------------------------------------------------------------------
# HTML + extra Markdown extensions (parametrize ext_markdown, use autodoc)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ext_markdown", [{"markdown_extensions": [{"footnotes": {}}]}], indirect=["ext_markdown"])
def test_footnote_isolation_with_helper(autodoc: _AutodocHelper) -> None:
    """Footnotes don't leak across separate autodoc blocks — helper edition."""
    output = autodoc.convert(
        """
        Top.[^aaa]

        ::: tests.fixtures.footnotes.func_a

        ::: tests.fixtures.footnotes.func_b

        ::: tests.fixtures.footnotes.func_c

        [^aaa]: Top footnote
        """,
    )
    # Each footnote appears exactly once in the combined output.
    assert output.count("Footnote A") == 1
    assert output.count("Footnote B") == 1
    assert output.count("Top footnote") == 1


@pytest.mark.parametrize(
    "ext_markdown",
    [{"markdown_extensions": [{"toc": {"permalink": True}}]}],
    indirect=["ext_markdown"],
)
def test_nested_autodoc_toc_with_helper(autodoc: _AutodocHelper) -> None:
    """Nested autodoc produces correct TOC hierarchy — verified via helper."""
    output = autodoc.convert(
        """
        # ::: tests.fixtures.nesting.Class
            options:
                members: false
                show_root_heading: true
        """,
    )
    autodoc.assert_html_contains(
        output,
        'id="tests.fixtures.nesting.Class"',
        'id="tests.fixtures.nesting.Class.method"',
    )

    class_entry = autodoc.assert_toc_contains(name="Class")
    autodoc.assert_toc_entry_has_children(class_entry, "tests.fixtures.nesting.Class.method")

    method_entry = autodoc.assert_toc_contains(id="tests.fixtures.nesting.Class.method")
    assert method_entry["name"] == "method"
    assert method_entry["children"] == []


# ---------------------------------------------------------------------------
# TOC token assertions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ext_markdown",
    [{"markdown_extensions": [{"toc": {"permalink": "@@@"}}]}],
    indirect=["ext_markdown"],
)
class TestTocAssertions:
    """Prove TOC helpers work against a realistic multi-level TOC."""

    def _convert(self, autodoc: _AutodocHelper) -> str:
        return autodoc.convert(
            """
            # aa

            ::: tests.fixtures.headings
                options:
                    show_root_toc_entry: false

            # bb
            """,
        )

    def test_toc_contains_by_id(self, autodoc: _AutodocHelper) -> None:
        self._convert(autodoc)
        entry = autodoc.assert_toc_contains(id="tests.fixtures.headings--foo")
        assert entry["name"] == "Foo"

    def test_toc_contains_by_name(self, autodoc: _AutodocHelper) -> None:
        self._convert(autodoc)
        entry = autodoc.assert_toc_contains(name="Bar")
        assert entry["id"] == "tests.fixtures.headings--bar"

    def test_toc_entry_children(self, autodoc: _AutodocHelper) -> None:
        self._convert(autodoc)
        root = autodoc.assert_toc_contains(id="aa")
        autodoc.assert_toc_entry_has_children(root, "tests.fixtures.headings--foo")

    def test_find_toc_entry_helper(self, autodoc: _AutodocHelper) -> None:
        """The standalone ``find_toc_entry`` function finds deeply nested entries."""
        self._convert(autodoc)
        baz = find_toc_entry(autodoc.toc_tokens, name="Baz")
        assert baz is not None
        assert baz["id"] == "tests.fixtures.headings--baz"
        assert baz["level"] == 6

    def test_toc_not_found_gives_clear_error(self, autodoc: _AutodocHelper) -> None:
        self._convert(autodoc)
        with pytest.raises(AssertionError, match="TOC entry not found"):
            autodoc.assert_toc_contains(id="nonexistent-id")

    def test_permalink_not_duplicated(self, autodoc: _AutodocHelper) -> None:
        output = self._convert(autodoc)
        # Permalink "@@@" appears exactly 5 times (aa, foo, bar, baz, bb).
        assert output.count("@@@") == 5


# ---------------------------------------------------------------------------
# Autorefs registration assertions
# ---------------------------------------------------------------------------


class TestAutorefsAssertions:
    """Prove the autorefs assertion helpers work end-to-end."""

    def test_identifiers_registered(self, plugin, autodoc: _AutodocHelper) -> None:
        """After rendering, the handler's aliases are in the autorefs secondary map."""
        handler = plugin._handlers.get_handler("python")  # ty: ignore[unresolved-attribute]
        ids = ("id1", "id2", "id3")
        handler.get_aliases = lambda _: ids  # ty: ignore[invalid-assignment]

        autodoc.set_page("foo")
        autodoc.render("tests.fixtures.headings")

        autodoc.assert_autorefs_registered("id1", "id2", "id3")

    def test_missing_registration_gives_clear_error(self, plugin, autodoc: _AutodocHelper) -> None:
        handler = plugin._handlers.get_handler("python")  # ty: ignore[unresolved-attribute]
        handler.get_aliases = lambda _: ("real_id",)  # ty: ignore[invalid-assignment]

        autodoc.set_page("foo")
        autodoc.render("tests.fixtures.headings")

        with pytest.raises(AssertionError, match="Identifiers not registered"):
            autodoc.assert_autorefs_registered("nonexistent_id")

    def test_get_registered_identifiers(self, plugin, autodoc: _AutodocHelper) -> None:
        handler = plugin._handlers.get_handler("python")  # ty: ignore[unresolved-attribute]
        handler.get_aliases = lambda _: ("alpha", "beta")  # ty: ignore[invalid-assignment]

        autodoc.set_page("page")
        autodoc.render("tests.fixtures.headings")

        registered = autodoc.get_registered_identifiers()
        assert "alpha" in registered
        assert "beta" in registered


# ---------------------------------------------------------------------------
# assert_contains_in_order utility
# ---------------------------------------------------------------------------


class TestAssertContainsInOrder:
    """Standalone ordered-substring assertion."""

    def test_passes_when_in_order(self) -> None:
        assert_contains_in_order(["a", "b", "c"], "aXbYc")

    def test_fails_when_out_of_order(self) -> None:
        with pytest.raises(AssertionError):
            assert_contains_in_order(["c", "a"], "aXbYc")

    def test_fails_when_missing(self) -> None:
        with pytest.raises(AssertionError, match="Expected .+ not found"):
            assert_contains_in_order(["a", "z"], "aXbYc")

    @pytest.mark.parametrize("ext_markdown", [{"markdown_extensions": [{"attr_list": {}}]}], indirect=["ext_markdown"])
    def test_anchor_backup_ordering(self, autodoc: _AutodocHelper) -> None:
        """Anchors with empty href are backed up before their prefixed versions."""
        output = autodoc.render("tests.fixtures.markdown_anchors")

        assert_contains_in_order(
            [
                'id="anchor"',
                'id="tests.fixtures.markdown_anchors--anchor"',
                'id="heading-anchor-1"',
                'id="tests.fixtures.markdown_anchors--heading-anchor-1"',
            ],
            output,
        )

        # href anchors are prefixed but originals removed.
        autodoc.assert_html_not_contains(output, 'href="#has-href1"', 'href="#has-href2"')
        autodoc.assert_html_contains(
            output,
            'href="#tests.fixtures.markdown_anchors--has-href1"',
            'href="#tests.fixtures.markdown_anchors--has-href2"',
        )


# ---------------------------------------------------------------------------
# convert() multi-block scenarios
# ---------------------------------------------------------------------------


class TestConvertMultiBlock:
    """The ``convert()`` method handles multi-block Markdown just like ``ext_markdown.convert``."""

    def test_preceding_text_preserved(self, autodoc: _AutodocHelper) -> None:
        output = autodoc.convert("**preceding**\n::: tests.fixtures.headings")
        autodoc.assert_html_contains(output, "<strong>preceding</strong>", ">Foo</h2>")
        autodoc.assert_html_not_contains(output, ":::")

    @pytest.mark.parametrize("ext_markdown", [{"markdown_extensions": [{"admonition": {}}]}], indirect=["ext_markdown"])
    def test_dedup_headings_inside_admonition(self, autodoc: _AutodocHelper) -> None:
        output = autodoc.convert(
            """
            ::: tests.fixtures.headings_many.heading_1

            !!! note

                ::: tests.fixtures.headings_many.heading_2

            ::: tests.fixtures.headings_many.heading_3
            """,
        )
        assert output.count(">Heading one<") == 1
        assert output.count(">Heading two<") == 1
        assert output.count(">Heading three<") == 1

    def test_yaml_options_after_blank_line(self, autodoc: _AutodocHelper) -> None:
        output = autodoc.convert("::: tests.fixtures.headings\n\n    options:\n      heading_level: 2")
        autodoc.assert_html_not_contains(output, "<h1")

    def test_heading_level_override_via_yaml(self, autodoc: _AutodocHelper) -> None:
        output = autodoc.render("tests.fixtures.headings", heading_level=1)
        autodoc.assert_html_contains(output, "<h1")
