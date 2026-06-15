"""Pure utility functions shared across tools. No DB, no auth, no state."""

from fnmatch import fnmatch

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


def parse_page_range(pages_str: str, max_page: int) -> tuple[list[int], list[str]]:
    """Parse a page-range string like ``"1, 3-5, 8"`` into page numbers.

    Returns ``(pages, warnings)`` where *pages* is a sorted, deduplicated list
    of valid page numbers in ``[1, max_page]`` and *warnings* contains a
    human-readable message for every segment that could not be parsed.  Valid
    segments are always returned even when other segments are invalid.
    """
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
