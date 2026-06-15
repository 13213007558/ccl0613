#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Check consistency between Model Zoo tables in README.md and docs/model_zoo.md.

Validates:
  - Same set of model names in both files (per table section)
  - Experiment config links resolve to the same path
  - Weight download URLs match exactly
  - Numeric columns (mAP, Params, FLOPs, Speed) are identical
  - Table formatting: header row + separator row + data rows structure

Usage:
    python tools/check_model_zoo.py          # prints report, exits 1 on mismatch
    python tools/check_model_zoo.py --quiet   # only prints errors
"""

import os
import re
import sys
from typing import Dict, List, Tuple

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
README_PATH = os.path.join(REPO_ROOT, "README.md")
DOCS_PATH = os.path.join(REPO_ROOT, "docs", "model_zoo.md")

GITHUB_BASE = "https://github.com/Megvii-BaseDetection/YOLOX/blob/main/"

# ---------------------------------------------------------------------------
# Markdown table parsing
# ---------------------------------------------------------------------------

def _strip_bold(text: str) -> str:
    """Remove **bold** markers."""
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text.strip())


def _extract_model_name(cell: str) -> str:
    """Extract model name from a markdown link cell like [YOLOX-s](./exps/...)."""
    m = re.match(r"\[(.+?)\]\((.+?)\)", cell.strip())
    if m:
        return m.group(1).strip()
    return cell.strip()


def _extract_exp_path(cell: str) -> str:
    """Extract experiment config path, normalising relative / absolute URLs."""
    m = re.match(r"\[.+?\]\((.+?)\)", cell.strip())
    if not m:
        return ""
    url = m.group(1).strip()
    # Normalise absolute GitHub URL to relative path
    if url.startswith(GITHUB_BASE):
        url = "./" + url[len(GITHUB_BASE):]
    return url


def _extract_weight_urls(cell: str) -> List[str]:
    """Extract all weight download URLs from a cell."""
    return [m.group(1) for m in re.finditer(r"\[[^\]]*?\]\((.+?)\)", cell)]


def _is_table_row(line: str) -> bool:
    return line.strip().startswith("|")


def _is_separator(line: str) -> bool:
    """Return True if line is a markdown table separator (e.g. |---|---|)."""
    return bool(re.match(r"^\|[\s\-:|]+\|$", line.strip()))


def _split_cells(line: str) -> List[str]:
    """Split a table row into cells, stripping leading/trailing empty cells."""
    parts = line.strip().strip("|").split("|")
    return [c.strip() for c in parts]


def _find_tables(lines: List[str]) -> List[List[List[str]]]:
    """
    Find all markdown tables in a list of lines.
    Returns a list of tables, each table being a list of rows (list of cell strings).
    Only tables that have a model-name link in the first column are returned.
    """
    tables = []
    i = 0
    while i < len(lines):
        if _is_table_row(lines[i]):
            # Collect consecutive table rows
            block_start = i
            block = []
            while i < len(lines) and _is_table_row(lines[i]):
                block.append(lines[i])
                i += 1
            # Must have at least header + separator + 1 data row
            if len(block) >= 3 and _is_separator(block[1]):
                # Check if first data column contains a model link
                data_cells = _split_cells(block[2])
                if data_cells and re.search(r"\[.+?\]\(.+?\)", data_cells[0]):
                    tables.append([_split_cells(row) for row in block])
        else:
            i += 1
    return tables


def _get_section_label(lines: List[str], table_start: int) -> str:
    """Walk backwards from table_start to find a section heading."""
    for j in range(table_start - 1, max(table_start - 6, -1), -1):
        stripped = lines[j].strip()
        if stripped.startswith("#"):
            return stripped.lstrip("#").strip()
        if stripped.startswith("<summary>"):
            m = re.search(r"<summary>(.+?)</summary>", stripped)
            if m:
                return "Legacy-" + m.group(1).strip()
    return f"table@line{table_start}"


def _find_tables_with_labels(text: str) -> List[Tuple[str, List[List[str]]]]:
    """Return [(section_label, table_rows), ...]."""
    lines = text.splitlines()
    raw_tables = _find_tables(lines)

    # Re-find table start line indices to pair with labels
    result = []
    table_idx = 0
    i = 0
    while i < len(lines) and table_idx < len(raw_tables):
        if _is_table_row(lines[i]):
            block_start = i
            while i < len(lines) and _is_table_row(lines[i]):
                i += 1
            label = _get_section_label(lines, block_start)
            result.append((label, raw_tables[table_idx]))
            table_idx += 1
        else:
            i += 1
    return result


# ---------------------------------------------------------------------------
# Comparison logic
# ---------------------------------------------------------------------------

def _compare_tables(
    readme_tables: List[Tuple[str, List[List[str]]]],
    docs_tables: List[Tuple[str, List[List[str]]]],
) -> List[str]:
    """Compare matching tables and return a list of error strings."""
    errors = []

    # Build lookup by section label
    readme_map = {label: rows for label, rows in readme_tables}
    docs_map = {label: rows for label, rows in docs_tables}

    all_labels = list(dict.fromkeys(
        [l for l, _ in readme_tables] + [l for l, _ in docs_tables]
    ))

    for label in all_labels:
        if label not in readme_map:
            errors.append(f"[{label}] Table exists in docs/model_zoo.md but NOT in README.md")
            continue
        if label not in docs_map:
            errors.append(f"[{label}] Table exists in README.md but NOT in docs/model_zoo.md")
            continue

        r_rows = readme_map[label]
        d_rows = docs_map[label]

        # Header comparison (row 0)
        r_header = r_rows[0]
        d_header = d_rows[0]
        if len(r_header) != len(d_header):
            errors.append(
                f"[{label}] Column count mismatch: README has {len(r_header)} cols, "
                f"docs has {len(d_header)} cols"
            )
            continue

        # Data rows (skip header=0, separator=1)
        r_data = r_rows[2:]
        d_data = d_rows[2:]
        if len(r_data) != len(d_data):
            errors.append(
                f"[{label}] Row count mismatch: README has {len(r_data)} data rows, "
                f"docs has {len(d_data)} data rows"
            )
            continue

        for row_idx, (r_row, d_row) in enumerate(zip(r_data, d_data)):
            # --- Model name (col 0) ---
            r_name = _extract_model_name(r_row[0])
            d_name = _extract_model_name(d_row[0])
            if r_name != d_name:
                errors.append(
                    f"[{label}] row {row_idx}: model name mismatch — "
                    f"README='{r_name}', docs='{d_name}'"
                )

            # --- Exp link (col 0) ---
            r_exp = _extract_exp_path(r_row[0])
            d_exp = _extract_exp_path(d_row[0])
            if r_exp != d_exp:
                errors.append(
                    f"[{label}] row {row_idx} ({r_name}): exp link mismatch — "
                    f"README='{r_exp}', docs='{d_exp}'"
                )

            # --- Weight URLs (last column) ---
            r_weights = _extract_weight_urls(r_row[-1])
            d_weights = _extract_weight_urls(d_row[-1])
            if r_weights != d_weights:
                errors.append(
                    f"[{label}] row {row_idx} ({r_name}): weight URL mismatch —\n"
                    f"    README: {r_weights}\n"
                    f"    docs:   {d_weights}"
                )

            # --- Numeric columns (all columns between model and weights) ---
            for col in range(1, len(r_row) - 1):
                r_val = _strip_bold(r_row[col]).strip()
                d_val = _strip_bold(d_row[col]).strip()
                if r_val != d_val:
                    header_name = _strip_bold(r_header[col]) if col < len(r_header) else f"col{col}"
                    errors.append(
                        f"[{label}] row {row_idx} ({r_name}), col '{header_name}': "
                        f"value mismatch — README='{r_val}', docs='{d_val}'"
                    )

    return errors


def _check_table_format(
    tables: List[Tuple[str, List[List[str]]]],
    raw_lines: List[str],
    source: str,
) -> List[str]:
    """Check basic table formatting rules."""
    errors = []
    for label, rows in tables:
        if len(rows) < 3:
            errors.append(f"[{source}][{label}] Table has fewer than 3 rows (header+sep+data)")
        # Separator should be row index 1
        # (already guaranteed by parser, but double-check cell count consistency)
        header_cols = len(rows[0])
        for i, row in enumerate(rows[2:], start=0):
            if len(row) != header_cols:
                errors.append(
                    f"[{source}][{label}] data row {i} has {len(row)} cols, "
                    f"expected {header_cols}"
                )

    # Check every table row in the raw text ends with '|'
    for idx, line in enumerate(raw_lines, start=1):
        stripped = line.strip()
        if stripped.startswith("|") and not _is_separator(stripped) and not stripped.endswith("|"):
            errors.append(
                f"[{source}] line {idx}: table row missing trailing '|': "
                f"{stripped[:80]}..."
            )
    return errors


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def check(quiet: bool = False) -> List[str]:
    """Run all checks and return list of error strings."""
    with open(README_PATH, "r", encoding="utf-8") as f:
        readme_text = f.read()
    with open(DOCS_PATH, "r", encoding="utf-8") as f:
        docs_text = f.read()

    readme_tables = _find_tables_with_labels(readme_text)
    docs_tables = _find_tables_with_labels(docs_text)

    readme_lines = readme_text.splitlines()
    docs_lines = docs_text.splitlines()

    errors: List[str] = []
    errors.extend(_check_table_format(readme_tables, readme_lines, "README.md"))
    errors.extend(_check_table_format(docs_tables, docs_lines, "docs/model_zoo.md"))
    errors.extend(_compare_tables(readme_tables, docs_tables))

    return errors


def main():
    quiet = "--quiet" in sys.argv or "-q" in sys.argv
    errors = check(quiet=quiet)
    if errors:
        print(f"Model Zoo consistency check FAILED ({len(errors)} issue(s)):\n")
        for e in errors:
            print(f"  ✗ {e}")
        sys.exit(1)
    else:
        if not quiet:
            print("Model Zoo consistency check PASSED.")
        sys.exit(0)


if __name__ == "__main__":
    main()
