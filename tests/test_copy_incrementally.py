"""Tests for the incremental high-water mark parsing used by CopyIncrementally."""

import pytest

from mara_pipelines.commands.sql import _parse_max_value


@pytest.mark.parametrize('result, expected', [
    # a normal timestamp value (header line followed by the value line)
    (['maxval\n', '2021-01-01 21:54:54\n'], '2021-01-01 21:54:54'),
    # a plain integer value
    (['maxval\n', '42\n'], '42'),
    # a value wrapped in double quotes -> surrounding quotes are stripped
    (['maxval\n', '"hello world"\n'], 'hello world'),
    # empty result: only the column header, no value row -> empty string
    (['maxval\n'], ''),
    # empty result: header followed by a blank value line -> empty string
    (['maxval\n', '\n'], ''),
    # header itself quoted by the database -> still recognised and removed
    (['"maxval"\n', '7\n'], '7'),
])
def test_parse_max_value(result, expected):
    assert _parse_max_value(result) == expected


def test_parse_max_value_preserves_value_containing_maxval():
    """
    Regression: a source value that contains the text ``maxval`` must not be
    corrupted. The parser previously removed every occurrence of the substring
    ``maxval`` (including from the value itself), which wrote a wrong
    high-water mark into the incremental copy status.
    """
    # unquoted value containing the header token as a substring
    assert _parse_max_value(['maxval\n', 'event-maxval-123\n']) == 'event-maxval-123'
    # quoted value containing the header token as a substring
    assert _parse_max_value(['maxval\n', '"some maxval string"\n']) == 'some maxval string'
    # a value that is exactly the header token is preserved as well
    assert _parse_max_value(['maxval\n', 'maxval\n']) == 'maxval'
