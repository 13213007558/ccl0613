"""Demonstrates tests/helpers/markdown_fixtures, the LLM Wiki analogue of an
mkdocstrings autodoc test helper.

Each test asserts a different *real* evidence type produced by the render /
reference pipeline — HTML output, the heading/anchor "TOC" stream, and
cross-reference (autorefs) registration — using the shared helper instead of
bespoke Parser construction or hand-assembled reference lookup dicts.
"""

from tests.helpers.markdown_fixtures import (
    assert_heading_outline,
    assert_sanitized_html,
    extract_reference_edges,
    make_doc,
    render,
)


# ── HTML output (sanitized HTML tokens) ────────────────────


def test_render_sanitizes_html_output():
    doc = render(
        '<p onclick="steal()">'
        '<a href="javascript:alert(1)">bad</a>'
        '<a href="https://example.com/ok" target="_blank">ok</a>'
        "<script>evil()</script>"
        "</p>"
    )

    assert_sanitized_html(
        doc,
        dropped=["onclick", "<script", "javascript:"],
        kept=['href="https://example.com/ok"', 'rel="noopener noreferrer"'],
    )


# ── Heading / anchor "TOC" stream ──────────────────────────


def test_render_exposes_heading_outline_and_anchors():
    doc = render(
        "<h1>Overview</h1><p>Intro.</p>"
        "<h2>Details</h2><p>More.</p>"
        "<h3>Edge cases</h3><p>Even more.</p>"
    )

    assert_heading_outline(doc, [(1, "Overview"), (2, "Details"), (3, "Edge cases")])

    # Heading anchors are stable webmd-h* ids (the autodoc permalink analogue),
    # unique per heading, and also present in the full stamped anchor stream.
    heading_ids = [el.id for el in doc.headings()]
    assert all(hid.startswith("webmd-h") for hid in heading_ids)
    assert len(set(heading_ids)) == 3
    assert set(heading_ids).issubset(set(doc.anchors()))


# ── Cross-reference (autorefs) registration ────────────────


def test_extract_reference_edges_registers_citation_and_wiki_link():
    corpus = [
        make_doc("src-attention", "attention-is-all-you-need.pdf", path="/"),
        make_doc("page-transformers", "transformers.md", path="/wiki/"),
        make_doc("page-current", "rlhf.md", path="/wiki/"),
    ]
    content = (
        "RLHF builds on transformers.[^1] See also [Transformers](./transformers.md).\n\n"
        "[^1]: attention-is-all-you-need.pdf, p.3"
    )

    edges = extract_reference_edges(content, page_id="page-current", corpus=corpus)

    # Footnote citation registers as a `cites` edge with the page number...
    assert {"target_id": "src-attention", "type": "cites", "page": 3} in edges
    # ...and the inline wiki link registers as a `links_to` edge.
    assert {"target_id": "page-transformers", "type": "links_to", "page": None} in edges
    assert len(edges) == 2
