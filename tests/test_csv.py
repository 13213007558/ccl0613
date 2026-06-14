# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandatab
"""
tests.test_csv
~~~~~~~~~~~~~~

Regression tests for riko.modules.csv — especially the interaction
between ``skip_rows``, ``col_names`` and ``has_header``.
"""

from riko import get_path
from riko.modules.csv import pipe

URL = get_path("spreadsheet.csv")
NUM_COLS = 28
COL_NAMES = ["col_%d" % i for i in range(NUM_COLS)]


# ---- default behaviour (unchanged) ----


def test_default_pipe():
    """Default config returns items keyed by the file's header row."""
    result = next(pipe(conf={"url": URL}))
    assert result["mileage"] == "7213"


def test_default_row_count():
    """Default config yields one item per data row (header excluded)."""
    rows = list(pipe(conf={"url": URL}))
    assert len(rows) == 645


# ---- col_names with has_header=True (unchanged) ----


def test_col_names_with_header():
    """col_names replaces the header when has_header=True."""
    rows = list(pipe(conf={"url": URL, "col_names": COL_NAMES}))
    assert len(rows) == 645
    assert rows[0]["col_14"] == "7213"


# ---- the bug-fix: has_header=False + col_names + skip_rows ----


def test_has_header_false_col_names_skip_rows():
    """Regression: skip_rows + col_names + has_header=False must keep
    column alignment and not drop the first valid data row."""
    rows = list(
        pipe(
            conf={
                "url": URL,
                "skip_rows": 1,
                "col_names": COL_NAMES,
                "has_header": False,
            }
        )
    )
    # skip_rows=1 skips the original header; row 1 (Joyce) is the
    # first data row and must be present with correct alignment.
    assert rows[0]["col_0"] == "Joyce"
    assert rows[0]["col_14"] == "7213"
    assert rows[1]["col_0"] == "Connarty"
    assert rows[1]["col_14"] == "6049"


def test_has_header_false_col_names_no_skip():
    """has_header=False + col_names + skip_rows=0 keeps every row."""
    rows = list(
        pipe(
            conf={
                "url": URL,
                "skip_rows": 0,
                "col_names": COL_NAMES,
                "has_header": False,
            }
        )
    )
    # No rows skipped: the original header text becomes the first
    # data row, followed by all 645 data rows.
    assert len(rows) == 646
    assert rows[0]["col_0"] == "Member"
    assert rows[1]["col_0"] == "Joyce"
    assert rows[1]["col_14"] == "7213"


def test_has_header_false_col_names_skip_multiple():
    """skip_rows>1 + col_names + has_header=False skips the right
    number of leading rows and preserves alignment."""
    rows = list(
        pipe(
            conf={
                "url": URL,
                "skip_rows": 3,
                "col_names": COL_NAMES,
                "has_header": False,
            }
        )
    )
    # Skip header, Joyce, Connarty → first data row is Carmichael
    assert rows[0]["col_0"] == "Carmichael"
    assert rows[0]["col_14"] == "1680"


# ---- skip_rows with has_header=True (unchanged) ----


def test_skip_rows_with_header():
    """skip_rows + has_header=True uses the correct row as header."""
    rows = list(pipe(conf={"url": URL, "skip_rows": 2}))
    assert len(rows) == 643
