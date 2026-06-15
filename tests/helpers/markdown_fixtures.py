"""Reusable fixtures + assertion helpers for the markdown / HTML render tests.

This is the LLM Wiki analogue of an mkdocstrings *autodoc* test helper. Instead
of mkdocstrings handlers + autorefs, it targets the two pieces of this repo that
turn content into rendered evidence:

* ``api/html_parser`` — the HTML -> Markdown ``Parser`` (HTML output, headings,
  anchors, plaintext, block elements).
* ``api/services/references`` — footnote citation + wiki cross-reference
  extraction (the "autorefs registration" analogue).

New edge-case tests (footnotes, headings, anchors, HTML tokens, nested blocks,
cross-references) should reach for these helpers instead of re-deriving Parser
setup or hand-assembling the three reference lookup dicts every time.

Test-only: this module lives under ``tests/`` and is never imported by the
``api`` or ``mcp`` production packages. It relies on ``tests/conftest.py``
having put ``api/`` on ``sys.path``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Optional

from html_parser import Parser
from html_parser.models import Element, ParseResult
from services import references as _refs

# Re-exported so citation-parsing tests can import everything from one place
# instead of loading api/services/references.py by hand.
parse_citation_filename = _refs.parse_citation_filename

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")


# ── Rendering fixtures ─────────────────────────────────────


@dataclass
class RenderedDoc:
    """Every form of evidence a render test might assert on, captured once.

    A test no longer has to construct a ``Parser``, call ``parse()``, and then
    dig ``content`` / ``plaintext`` / ``elements`` / sanitized HTML out of it by
    hand. Build one with :func:`render`.
    """

    html_input: str
    parser: Parser
    result: ParseResult
    _sanitized: Optional[str] = field(default=None, repr=False)

    @property
    def markdown(self) -> str:
        return self.result.content

    @property
    def plaintext(self) -> str:
        return self.result.plaintext

    @property
    def elements(self) -> list[Element]:
        return self.result.elements

    def headings(self) -> list[Element]:
        """Heading elements in document order.

        There is no separate table-of-contents structure in this repo; the
        ordered stream of ``kind == "heading"`` elements *is* the TOC token
        stream, so assertions about the outline read off this list.
        """
        return [e for e in self.result.elements if e.kind == "heading"]

    def anchors(self) -> list[str]:
        """Stable anchor ids stamped onto every block element.

        These are the ``webmd-<kind><idx>-<digest>`` ids written back onto the
        DOM during ``parse()`` (the autodoc permalink/anchor analogue).
        """
        return [e.id for e in self.result.elements]

    def element_kinds(self) -> list[str]:
        return [e.kind for e in self.result.elements]

    def sanitized_html(self) -> str:
        """The sanitized HTML serialization (``Parser.html(sanitize=True)``).

        Taken from the same parsed instance so URL rewriting performed during
        ``parse()`` is reflected, matching how the parser is used in app code.
        Cached because sanitization mutates the underlying DOM.
        """
        if self._sanitized is None:
            self._sanitized = self.parser.html(sanitize=True)
        return self._sanitized


def render(
    html: str,
    *,
    url: str = "",
    content_only: bool = False,
    highlights: Optional[list[dict]] = None,
) -> RenderedDoc:
    """Parse ``html`` once and bundle all rendering evidence into a RenderedDoc."""
    parser = Parser(html, url=url, content_only=content_only)
    result = parser.parse(highlights=highlights)
    return RenderedDoc(html_input=html, parser=parser, result=result)


def plaintext(html: str, *, content_only: bool = False) -> str:
    """Canonical plaintext for ``html`` (mirrors the one-liner several parser
    tests define locally as ``_plain``)."""
    return render(html, content_only=content_only).plaintext


# ── Assertion helpers ──────────────────────────────────────


def heading_outline(doc: RenderedDoc) -> list[tuple[int, str]]:
    """Reduce the heading stream to ``(level, text)`` pairs.

    Level comes from the leading ``#`` count in each heading element's markdown
    content, e.g. ``"## Section A"`` -> ``(2, "Section A")``.
    """
    outline: list[tuple[int, str]] = []
    for el in doc.headings():
        match = _HEADING_RE.match(el.content.strip())
        if match:
            outline.append((len(match.group(1)), match.group(2).strip()))
    return outline


def assert_heading_outline(
    doc: RenderedDoc, expected: list[tuple[int, str]]
) -> None:
    """Assert the rendered heading 'TOC' equals ``expected`` ``(level, text)``."""
    actual = heading_outline(doc)
    assert actual == expected, f"heading outline {actual!r} != expected {expected!r}"


def assert_sanitized_html(
    doc: RenderedDoc,
    *,
    dropped: Iterable[str] = (),
    kept: Iterable[str] = (),
) -> None:
    """Assert substrings are absent from / present in the sanitized HTML.

    Collapses the repetitive ``assert "onclick" not in out`` / ``assert ... in
    out`` blocks that HTML-output tests would otherwise spell out one by one.
    """
    out = doc.sanitized_html()
    for token in dropped:
        assert token not in out, f"expected {token!r} to be stripped from sanitized HTML"
    for token in kept:
        assert token in out, f"expected {token!r} to be preserved in sanitized HTML"


# ── Cross-reference (autorefs) fixtures ────────────────────


def make_doc(
    doc_id: str,
    filename: str,
    *,
    path: str = "/",
    title: Optional[str] = None,
) -> dict:
    """A minimal source/page record shaped like the rows ``extract_references``
    expects. ``title`` defaults to ``filename``."""
    return {
        "id": doc_id,
        "filename": filename,
        "path": path,
        "title": title if title is not None else filename,
    }


def extract_reference_edges(
    content: str,
    *,
    page_id: str = "page-1",
    wiki_dir: str = "",
    corpus: list[dict],
) -> list[dict]:
    """Register references for ``content`` against ``corpus`` and return edges.

    Lookup dicts are built with the production ``build_lookup_maps`` so the test
    exercises the real registration path rather than three hand-assembled dicts.
    Each edge is ``{"target_id", "type": "cites"|"links_to", "page": int|None}``.
    """
    filename_to_doc, base_to_doc, wiki_path_to_doc = _refs.build_lookup_maps(corpus)
    return _refs.extract_references(
        content,
        page_id,
        wiki_dir,
        filename_to_doc,
        base_to_doc,
        wiki_path_to_doc,
    )
