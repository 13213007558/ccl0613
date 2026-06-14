"""Tests for the maxval high-water-mark parsing logic in CopyIncrementally."""

import pytest

from mara_pipelines.commands.sql import _parse_max_modification_value


class TestParseMaxModificationValue:
    """Unit tests for ``_parse_max_modification_value``.

    These cover the various output formats produced by different database
    backends (PostgreSQL ``--tuples-only``, psql default table format, etc.)
    and guard against the regression where a data value containing the literal
    substring ``maxval`` was silently corrupted.
    """

    # -- plain value (PostgreSQL --tuples-only / --no-align) ----------------

    def test_plain_timestamp(self):
        """A bare timestamp line, as returned by psql --tuples-only."""
        result = ['2024-01-15 10:30:00']
        assert _parse_max_modification_value(result) == '2024-01-15 10:30:00'

    def test_plain_integer(self):
        """A bare integer value."""
        result = ['42']
        assert _parse_max_modification_value(result) == '42'

    def test_plain_date(self):
        """A bare date value."""
        result = ['2024-06-01']
        assert _parse_max_modification_value(result) == '2024-06-01'

    # -- value containing the word "maxval" (the regression case) ----------

    def test_value_containing_maxval(self):
        """Data value that includes 'maxval' as a substring must NOT be corrupted."""
        result = ['maxval_2024_active']
        assert _parse_max_modification_value(result) == 'maxval_2024_active'

    def test_value_starting_with_maxval(self):
        """Data value starting with 'maxval'."""
        result = ['maxval:2024-01-01']
        assert _parse_max_modification_value(result) == 'maxval:2024-01-01'

    def test_value_ending_with_maxval(self):
        """Data value ending with 'maxval'."""
        result = ['prefix_maxval']
        assert _parse_max_modification_value(result) == 'prefix_maxval'

    def test_value_with_multiple_maxval_occurrences(self):
        """Data value with 'maxval' appearing multiple times."""
        result = ['maxval_maxval_maxval']
        assert _parse_max_modification_value(result) == 'maxval_maxval_maxval'

    # -- quoted string values -----------------------------------------------

    def test_quoted_string(self):
        """A double-quoted value should have its quotes stripped."""
        result = ['"2024-01-15 10:30:00"']
        assert _parse_max_modification_value(result) == '2024-01-15 10:30:00'

    def test_quoted_string_containing_maxval(self):
        """A double-quoted value that contains 'maxval'."""
        result = ['"status_maxval_confirmed"']
        assert _parse_max_modification_value(result) == 'status_maxval_confirmed'

    # -- empty / no-data results -------------------------------------------

    def test_empty_list(self):
        """An empty result list returns None."""
        assert _parse_max_modification_value([]) is None

    def test_only_whitespace_lines(self):
        """Lines that are only whitespace are skipped; result is None."""
        assert _parse_max_modification_value(['  ', '\t', '']) is None

    def test_single_empty_string_line(self):
        """A single empty string line returns None."""
        assert _parse_max_modification_value(['']) is None

    # -- output with header + separator + row count -------------------------

    def test_psql_aligned_format_with_header(self):
        """psql default aligned output includes header, separator, and row count."""
        result = [
            '    maxval    ',
            '--------------',
            ' 2024-01-15 10:30:00',
            '(1 row)',
        ]
        assert _parse_max_modification_value(result) == '2024-01-15 10:30:00'

    def test_psql_aligned_format_multiple_rows(self):
        """psql row-count line with plural 'rows'."""
        result = [
            ' maxval ',
            '--------',
            ' 100',
            '(5 rows)',
        ]
        assert _parse_max_modification_value(result) == '100'

    def test_header_only_no_data(self):
        """Only a header and separator with no data returns None."""
        result = [
            ' maxval ',
            '--------',
            '(0 rows)',
        ]
        assert _parse_max_modification_value(result) is None

    # -- edge cases ---------------------------------------------------------

    def test_value_with_leading_trailing_whitespace(self):
        """Whitespace around the value is stripped."""
        result = ['  2024-01-15 10:30:00  ']
        assert _parse_max_modification_value(result) == '2024-01-15 10:30:00'

    def test_value_with_newline_characters(self):
        """Lines may contain trailing newline characters."""
        result = ['2024-01-15 10:30:00\n']
        assert _parse_max_modification_value(result) == '2024-01-15 10:30:00'

    def test_only_separator_and_row_count(self):
        """Separator and row-count lines without actual data returns None."""
        result = ['----------', '(1 row)']
        assert _parse_max_modification_value(result) is None
