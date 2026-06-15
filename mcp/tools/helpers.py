"""Pure utility functions shared across tools. No DB, no auth, no state."""

from fnmatch import fnmatch
from typing import NamedTuple

from config import settings

MAX_LIST = 50
MAX_SEARCH = 20


def deep_link(kb_slug: str, path: str, filename: str) -> str:
    full = (path.rstrip("/") + "/" + filename).lstrip("/")
    return f"{settings.APP_URL}/wikis/{kb_slug}/{full}"


def glob_match(filepath: str, pattern: str) -> bool:
    return fnmatch(filepath, pattern)


def resolve_path(path: str) -> tuple[str, str]:
    path_clean = path.lstrip("/")
    if "/" in path_clean:
        dir_path = "/" + path_clean.rsplit("/", 1)[0] + "/"
        filename = path_clean.rsplit("/", 1)[1]
    else:
        dir_path = "/"
        filename = path_clean
    return dir_path, filename


class PageSelection(NamedTuple):
    """Result of parsing a page-range spec.

    `pages` is the sorted, de-duplicated list of valid page numbers.
    `invalid` holds the original fragments that could not be interpreted, so a
    caller can surface a clear hint without discarding the pages that parsed.
    """

    pages: list[int]
    invalid: list[str]


def _page_int(token: str) -> int | None:
    """Return the int value of a bare page token, or None if it is not a plain
    base-10 integer. Guards int() against empty, signed, or non-ASCII-digit
    tokens (e.g. '', '-', '²') that would otherwise raise."""
    token = token.strip()
    return int(token) if token.isascii() and token.isdigit() else None


def parse_page_range(pages_str: str, max_page: int) -> PageSelection:
    """Parse a page spec like '1, 3-5, 8' into sorted page numbers.

    Each comma-separated fragment is parsed independently so one malformed
    fragment never discards the rest. Fragments that are non-numeric, empty
    ranges, reversed (e.g. '5-3'), incomplete (e.g. '3-'), or fully out of
    bounds are collected in the result's `invalid` list instead of raising.
    Empty fragments (from trailing or doubled commas) are ignored silently.
    """
    pages: set[int] = set()
    invalid: list[str] = []

    for raw in pages_str.split(","):
        part = raw.strip()
        if not part:
            continue
        if "-" in part:
            start_tok, _, end_tok = part.partition("-")
            start, end = _page_int(start_tok), _page_int(end_tok)
            if start is None or end is None or start > end:
                invalid.append(part)
                continue
            lo, hi = max(1, start), min(max_page, end)
            if lo > hi:
                invalid.append(part)
                continue
            pages.update(range(lo, hi + 1))
        else:
            p = _page_int(part)
            if p is not None and 1 <= p <= max_page:
                pages.add(p)
            else:
                invalid.append(part)

    return PageSelection(sorted(pages), invalid)
