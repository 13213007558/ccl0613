"""Tests for the flake8.violation.Violation class."""
from __future__ import annotations

from unittest import mock

import pytest

from flake8.violation import Violation


@pytest.mark.parametrize(
    "error_code,physical_line,expected_result",
    [
        ("E111", "a = 1", False),
        ("E121", "a = 1  # noqa: E111", False),
        ("E121", "a = 1  # noqa: E111,W123,F821", False),
        ("E111", "a = 1  # noqa: E111,W123,F821", True),
        ("W123", "a = 1  # noqa: E111,W123,F821", True),
        ("W123", "a = 1  # noqa: E111, W123,F821", True),
        ("E111", "a = 1  # noqa: E11,W123,F821", True),
        ("E121", "a = 1  # noqa:E111,W123,F821", False),
        ("E111", "a = 1  # noqa:E111,W123,F821", True),
        ("W123", "a = 1  # noqa:E111,W123,F821", True),
        ("W123", "a = 1  # noqa:E111, W123,F821", True),
        ("E111", "a = 1  # noqa:E11,W123,F821", True),
        ("E111", "a = 1  # noqa, analysis:ignore", True),
        ("E111", "a = 1  # noqa analysis:ignore", True),
        ("E111", "a = 1  # noqa - We do not care", True),
        ("E111", "a = 1  # noqa: We do not care", True),
        ("E111", "a = 1  # noqa:We do not care", True),
        ("ABC123", "a = 1  # noqa: ABC123", True),
        ("E111", "a = 1  # noqa: ABC123", False),
        ("ABC123", "a = 1  # noqa: ABC124", False),
    ],
)
def test_is_inline_ignored(error_code, physical_line, expected_result):
    """Verify that we detect inline usage of ``# noqa``."""
    error = Violation(error_code, "filename.py", 1, 1, "error text", None)
    # We want `None` to be passed as the physical line so we actually use our
    # monkey-patched linecache.getline value.

    with mock.patch("linecache.getline", return_value=physical_line):
        assert error.is_inline_ignored(False) is expected_result


def test_disable_is_inline_ignored():
    """Verify that is_inline_ignored exits immediately if disabling NoQA."""
    error = Violation("E121", "filename.py", 1, 1, "error text", "line")

    with mock.patch("linecache.getline") as getline:
        assert error.is_inline_ignored(True) is False

    assert getline.called is False


# -- matched_noqa_codes tests -----------------------------------------------


@pytest.mark.parametrize(
    "physical_line,expected",
    [
        # No noqa comment at all.
        ("a = 1", None),
        # Blanket noqa.
        ("a = 1  # noqa", []),
        ("a = 1  # NOQA", []),
        # Specific codes.
        ("a = 1  # noqa: E111,W123", ["E111", "W123"]),
        ("a = 1  # noqa: E111", ["E111"]),
        # Prefix code.
        ("a = 1  # noqa: E1", ["E1"]),
    ],
)
def test_matched_noqa_codes(physical_line, expected):
    """Verify matched_noqa_codes returns the codes from the noqa comment."""
    error = Violation("E111", "filename.py", 1, 1, "error text", None)
    with mock.patch("linecache.getline", return_value=physical_line):
        assert error.matched_noqa_codes(False) == expected


def test_matched_noqa_codes_disable_noqa():
    """Verify matched_noqa_codes returns None when noqa is disabled."""
    error = Violation("E111", "filename.py", 1, 1, "error text", "a = 1  # noqa")
    assert error.matched_noqa_codes(True) is None


def test_matched_noqa_codes_with_physical_line():
    """Verify matched_noqa_codes uses the physical_line attribute."""
    error = Violation(
        "E111", "filename.py", 1, 1, "text", "a = 1  # noqa: E111",
    )
    assert error.matched_noqa_codes(False) == ["E111"]
