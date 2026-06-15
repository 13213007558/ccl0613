"""Unit tests for MCP tool helpers (pure functions only, no DB).

The pure functions are copied here to avoid the mcp package namespace
collision (local mcp/ dir shadows the pip mcp package).
"""

from fnmatch import fnmatch


def resolve_path(path: str) -> tuple[str, str]:
    path_clean = path.lstrip("/")
    if "/" in path_clean:
        dir_path = "/" + path_clean.rsplit("/", 1)[0] + "/"
        filename = path_clean.rsplit("/", 1)[1]
    else:
        dir_path = "/"
        filename = path_clean
    return dir_path, filename


def glob_match(filepath: str, pattern: str) -> bool:
    return fnmatch(filepath, pattern)


def parse_page_range(pages_str: str, max_page: int) -> tuple[list[int], list[str]]:
    result: set[int] = set()
    warnings: list[str] = []

    for part in pages_str.split(","):
        part = part.strip()
        if not part:
            continue

        if "-" in part:
            segments = part.split("-", 1)
            start_str, end_str = segments[0].strip(), segments[1].strip()

            if not start_str or not end_str:
                warnings.append(f"Incomplete range: '{part}'")
                continue

            try:
                s, e = int(start_str), int(end_str)
            except ValueError:
                warnings.append(f"Invalid range: '{part}'")
                continue

            if s > e:
                warnings.append(f"Invalid range: '{part}' (start > end)")
                continue

            for p in range(max(1, s), min(max_page, e) + 1):
                result.add(p)
        else:
            if not part.lstrip("-").isdigit():
                warnings.append(f"Invalid page: '{part}'")
                continue
            p = int(part)
            if 1 <= p <= max_page:
                result.add(p)
            else:
                warnings.append(f"Page {p} out of range 1–{max_page}")

    return sorted(result), warnings


def deep_link(base_url: str, kb_slug: str, path: str, filename: str) -> str:
    full = (path.rstrip("/") + "/" + filename).lstrip("/")
    return f"{base_url}/wikis/{kb_slug}/{full}"


class TestResolvePath:

    def test_root_file(self):
        d, f = resolve_path("notes.md")
        assert d == "/"
        assert f == "notes.md"

    def test_nested_file(self):
        d, f = resolve_path("wiki/overview.md")
        assert d == "/wiki/"
        assert f == "overview.md"

    def test_deeply_nested(self):
        d, f = resolve_path("wiki/sub/deep/file.md")
        assert d == "/wiki/sub/deep/"
        assert f == "file.md"

    def test_leading_slash_stripped(self):
        d, f = resolve_path("/wiki/overview.md")
        assert d == "/wiki/"
        assert f == "overview.md"


class TestGlobMatch:

    def test_wildcard(self):
        assert glob_match("notes.md", "*.md")
        assert not glob_match("notes.txt", "*.md")

    def test_path_glob(self):
        assert glob_match("/wiki/overview.md", "/wiki/*.md")
        assert not glob_match("/sources/paper.pdf", "/wiki/*.md")


class TestParsePageRange:

    def test_single_page(self):
        pages, w = parse_page_range("3", 10)
        assert pages == [3]
        assert w == []

    def test_range(self):
        pages, w = parse_page_range("2-5", 10)
        assert pages == [2, 3, 4, 5]
        assert w == []

    def test_mixed(self):
        pages, w = parse_page_range("1, 3-5, 8", 10)
        assert pages == [1, 3, 4, 5, 8]
        assert w == []

    def test_clamped_to_max(self):
        pages, w = parse_page_range("8-15", 10)
        assert pages == [8, 9, 10]
        assert w == []

    def test_clamped_to_min(self):
        pages, w = parse_page_range("0-3", 10)
        assert pages == [1, 2, 3]
        assert w == []

    def test_out_of_range_warns(self):
        pages, w = parse_page_range("99", 10)
        assert pages == []
        assert len(w) == 1
        assert "99" in w[0]

    def test_deduplication(self):
        pages, w = parse_page_range("1-3, 2-4", 10)
        assert pages == [1, 2, 3, 4]
        assert w == []

    def test_empty_string(self):
        pages, w = parse_page_range("", 10)
        assert pages == []
        assert w == []

    # ── robustness edge cases ────────────────────────────────────────────

    def test_non_numeric_range_parts(self):
        """'abc-def' must not crash; should produce a warning."""
        pages, w = parse_page_range("abc-def", 10)
        assert pages == []
        assert any("abc-def" in msg for msg in w)

    def test_incomplete_range_start(self):
        """'-5' is incomplete; should warn, not crash."""
        pages, w = parse_page_range("-5", 10)
        assert pages == []
        assert any("Incomplete" in msg or "Invalid" in msg for msg in w)

    def test_incomplete_range_end(self):
        """'3-' is incomplete; should warn, not crash."""
        pages, w = parse_page_range("3-", 10)
        assert pages == []
        assert any("Incomplete" in msg or "Invalid" in msg for msg in w)

    def test_non_digit_single(self):
        """'abc' produces a warning, not a silent skip."""
        pages, w = parse_page_range("abc", 10)
        assert pages == []
        assert any("abc" in msg for msg in w)

    def test_mixed_valid_and_invalid(self):
        """Valid pages still returned alongside invalid-segment warnings."""
        pages, w = parse_page_range("1, abc, 3-5, xyz-9, 8", 10)
        assert pages == [1, 3, 4, 5, 8]
        assert len(w) == 2  # 'abc' and 'xyz-9'

    def test_reversed_range(self):
        """'5-3' (start > end) should warn."""
        pages, w = parse_page_range("5-3", 10)
        assert pages == []
        assert any("start > end" in msg for msg in w)

    def test_extra_whitespace(self):
        pages, w = parse_page_range("  1 ,  3 - 5 , 8  ", 10)
        assert pages == [1, 3, 4, 5, 8]
        assert w == []

    def test_trailing_comma(self):
        pages, w = parse_page_range("1,3,", 10)
        assert pages == [1, 3]
        assert w == []

    def test_only_whitespace(self):
        pages, w = parse_page_range("   ", 10)
        assert pages == []
        assert w == []

    def test_negative_single_page(self):
        pages, w = parse_page_range("-1", 10)
        # "-1" contains "-", so it's treated as a range with empty start
        assert pages == []
        assert w  # should have a warning


class TestDeepLink:

    def test_root_file(self):
        url = deep_link("http://localhost:3000", "my-kb", "/", "notes.md")
        assert url == "http://localhost:3000/wikis/my-kb/notes.md"

    def test_wiki_file(self):
        url = deep_link("http://localhost:3000", "my-kb", "/wiki/", "overview.md")
        assert url == "http://localhost:3000/wikis/my-kb/wiki/overview.md"

    def test_nested_path(self):
        url = deep_link("http://localhost:3000", "my-kb", "/wiki/sub/", "deep.md")
        assert url == "http://localhost:3000/wikis/my-kb/wiki/sub/deep.md"
