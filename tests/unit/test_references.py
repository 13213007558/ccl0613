from tests.helpers.markdown_fixtures import (
    extract_reference_edges,
    make_doc,
    parse_citation_filename,
)


def test_parse_citation_preserves_hyphenated_version_suffix():
    assert parse_citation_filename("2501.12948v2-2.pdf, p.5") == (
        "2501.12948v2-2.pdf",
        5,
    )


def test_parse_citation_markdown_link_keeps_page_suffix():
    assert parse_citation_filename("[paper.pdf](https://example.com/paper), p.7") == (
        "paper.pdf",
        7,
    )


def test_extract_references_matches_hyphenated_version_source():
    edges = extract_reference_edges(
        "DeepSeek-R1 uses reinforcement learning.[^1]\n\n[^1]: 2501.12948v2-2.pdf, p.5",
        page_id="page-1",
        corpus=[
            make_doc("source-1", "2501.12948v2-2.pdf", path="/", title="DeepSeek-R1"),
            make_doc("page-1", "deepseek-r1.md", path="/wiki/", title="DeepSeek-R1"),
        ],
    )

    assert edges == [{"target_id": "source-1", "type": "cites", "page": 5}]
