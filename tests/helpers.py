"""Reusable test helpers for mkdocstrings extension tests.

This module lives outside the ``src/`` tree so it is never included
in the production package or wheel.
"""

from __future__ import annotations

import re
from textwrap import dedent
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from markdown import Markdown


def assert_contains_in_order(items: list[str], string: str) -> None:
    """Assert that *items* appear in *string* in the given order.

    Arguments:
        items: Substrings that must appear, in order.
        string: The text to search in.

    Raises:
        AssertionError: If any item is missing or appears out of order.
    """
    index = 0
    for item in items:
        assert item in string[index:], f"Expected {item!r} not found after position {index}"
        index = string.index(item, index) + len(item)


def find_toc_entry(tokens: list[dict[str, Any]], *, id: str | None = None, name: str | None = None) -> dict[str, Any] | None:
    """Recursively search *tokens* for an entry matching *id* or *name*.

    Arguments:
        tokens: A list of TOC token dicts (as produced by the ``toc`` extension).
        id: The ``id`` value to match.
        name: The ``name`` value to match.

    Returns:
        The first matching token dict, or ``None``.
    """
    for token in tokens:
        if (id is None or token.get("id") == id) and (name is None or token.get("name") == name):
            return token
        found = find_toc_entry(token.get("children", []), id=id, name=name)
        if found is not None:
            return found
    return None


class _AutodocHelper:
    """Thin wrapper around a :class:`~markdown.Markdown` instance that has the
    ``MkdocstringsExtension`` registered.

    Provides convenience methods for converting autodoc instructions and
    asserting on the resulting HTML output, TOC token structure, and
    autorefs anchor registration.
    """

    def __init__(self, md: Markdown) -> None:
        self._md = md

    # -- Markdown proxy -------------------------------------------------------

    @property
    def md(self) -> Markdown:
        """The underlying :class:`~markdown.Markdown` instance."""
        return self._md

    @property
    def toc_tokens(self) -> list[dict[str, Any]]:
        """Shortcut to ``md.toc_tokens`` (populated after :meth:`convert`)."""
        return self._md.toc_tokens  # type: ignore[attr-defined]

    def convert(self, text: str) -> str:
        """Convert arbitrary Markdown *text* (same as ``md.convert``)."""
        return self._md.convert(dedent(text))

    def render(self, identifier: str, /, **options: Any) -> str:
        """Convert a single ``::: identifier`` block with optional YAML *options*.

        Arguments:
            identifier: The dotted path to document (e.g. ``tests.fixtures.headings``).
            **options: Key/value pairs serialized as YAML ``options:`` block.

        Returns:
            The rendered HTML string.
        """
        return self._md.convert(self.autodoc_instruction(identifier, **options))

    # -- Autodoc instruction builder ------------------------------------------

    @staticmethod
    def autodoc_instruction(identifier: str, /, **options: Any) -> str:
        """Build a ``::: identifier`` Markdown block with YAML *options*.

        Arguments:
            identifier: The object path.
            **options: YAML options (Python values, will be formatted as YAML).

        Returns:
            A string ready to be fed to :meth:`convert`.
        """
        if not options:
            return f"::: {identifier}"
        lines = [f"::: {identifier}", "    options:"]
        for key, value in options.items():
            if isinstance(value, bool):
                lines.append(f"      {key}: {'true' if value else 'false'}")
            elif isinstance(value, (list, tuple)):
                lines.append(f"      {key}:")
                for item in value:
                    lines.append(f"        - {item}")
            else:
                lines.append(f"      {key}: {value}")
        return "\n".join(lines)

    # -- HTML assertions ------------------------------------------------------

    def assert_html_contains(self, output: str, *fragments: str) -> None:
        """Assert that every *fragment* is a substring of *output*.

        Raises:
            AssertionError: With a message naming the first missing fragment.
        """
        for fragment in fragments:
            assert fragment in output, f"Expected fragment not found in HTML output:\n  {fragment!r}\n\nOutput:\n{output}"

    def assert_html_not_contains(self, output: str, *fragments: str) -> None:
        """Assert that no *fragment* appears in *output*.

        Raises:
            AssertionError: With a message naming the first unexpected fragment.
        """
        for fragment in fragments:
            assert fragment not in output, f"Unexpected fragment found in HTML output:\n  {fragment!r}\n\nOutput:\n{output}"

    def assert_html_matches(self, output: str, pattern: str) -> re.Match[str]:
        """Assert that *output* matches the regex *pattern* (via :func:`re.search`).

        Returns:
            The match object.

        Raises:
            AssertionError: If the pattern does not match.
        """
        match = re.search(pattern, output)
        assert match is not None, f"Pattern {pattern!r} did not match HTML output:\n\n{output}"
        return match

    # -- TOC assertions -------------------------------------------------------

    def assert_toc_contains(self, *, id: str | None = None, name: str | None = None) -> dict[str, Any]:
        """Assert that :attr:`toc_tokens` has an entry matching *id* and/or *name*.

        Returns:
            The matched TOC token dict.

        Raises:
            AssertionError: If no matching entry is found.
        """
        entry = find_toc_entry(self.toc_tokens, id=id, name=name)
        assert entry is not None, (
            f"TOC entry not found (id={id!r}, name={name!r}).\n"
            f"Actual toc_tokens:\n{self.toc_tokens!r}"
        )
        return entry

    def assert_toc_entry_has_children(
        self,
        entry: dict[str, Any],
        *child_ids: str,
    ) -> None:
        """Assert that *entry* has direct children whose ``id`` values match *child_ids* (in order).

        Raises:
            AssertionError: If the children ids do not match.
        """
        actual_ids = [c["id"] for c in entry.get("children", [])]
        assert actual_ids == list(child_ids), f"Expected child ids {list(child_ids)}, got {actual_ids}"

    # -- Autorefs assertions --------------------------------------------------

    def _get_autorefs(self) -> Any:
        return self._md.parser.blockprocessors["mkdocstrings"]._autorefs

    def set_page(self, url: str = "page") -> None:
        """Set the autorefs *current_page* so that anchors are registered.

        Must be called **before** :meth:`convert`/:meth:`render` for the
        registration assertions to be meaningful.
        """

        class _Page:
            pass

        page = _Page()
        page.url = url  # type: ignore[attr-defined]
        self._get_autorefs().current_page = page

    def get_registered_identifiers(self) -> dict[str, str]:
        """Return a copy of the autorefs secondary URL map (identifier → URL)."""
        return dict(self._get_autorefs()._secondary_url_map)

    def assert_autorefs_registered(self, *identifiers: str) -> None:
        """Assert that every *identifier* has been registered with autorefs.

        :meth:`set_page` must have been called before converting.

        Raises:
            AssertionError: Naming all missing identifiers.
        """
        registered = self.get_registered_identifiers()
        missing = [i for i in identifiers if i not in registered]
        assert not missing, (
            f"Identifiers not registered in autorefs: {missing}\n"
            f"Registered: {sorted(registered)}"
        )
