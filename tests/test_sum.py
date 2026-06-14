# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
tests.test_sum
~~~~~~~~~~~~~~

Regression tests for ``riko.modules.sum`` null-value handling.

Verifies that the sum pipe gracefully handles empty strings, ``None``,
missing numeric fields, and other nullish values while preserving
``Decimal`` precision, grouped output, and backward compatibility with
existing examples.
"""
from itertools import repeat
from decimal import Decimal

from meza.fntools import Objectify
from riko.modules.sum import pipe, parser


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _objconf(**kwargs):
    """Build an Objectify config with sensible defaults."""
    defaults = {"sum_key": "content", "group_key": None}
    defaults.update(kwargs)
    return Objectify(defaults)


def _parse(stream, objconf, **kwargs):
    """Call ``parser`` directly, wiring up the ``tuples`` argument."""
    tuples = zip(stream, repeat(objconf))
    kwargs.setdefault("assign", "sum")
    return parser(stream, objconf, tuples, **kwargs)


# ---------------------------------------------------------------------------
# Backward compatibility -- existing doctest scenarios must still pass
# ---------------------------------------------------------------------------

class TestBackwardCompatibility:
    """Ensure the fix does not alter behaviour for clean numeric streams."""

    def test_basic_sum(self):
        """Sum of range(5) via pipe equals Decimal('10')."""
        stream = pipe({"content": x} for x in range(5))
        assert next(stream) == {"sum": Decimal("10")}

    def test_basic_sum_parser(self):
        """Sum of range(5) via parser equals Decimal('10')."""
        stream = [{"content": x} for x in range(5)]
        conf = _objconf(sum_key="content")
        result = _parse(stream, conf, assign="content")
        assert result == {"content": Decimal("10")}

    def test_grouped_sum(self):
        """Grouped summation produces correct per-group totals."""
        conf = _objconf(sum_key="amount", group_key="x")
        stream = [
            {"amount": 2, "x": "one"},
            {"amount": 1, "x": "one"},
            {"amount": 2, "x": "two"},
        ]
        summed = list(_parse(stream, conf))
        assert summed == [{"one": Decimal("3")}, {"two": Decimal("2")}]

    def test_pipe_grouped_sum(self):
        """Grouped summation via the high-level ``pipe`` interface."""
        stream = [
            {"amount": 2, "x": "one"},
            {"amount": 1, "x": "one"},
            {"amount": 2, "x": "two"},
        ]
        summed = list(pipe(stream, conf={"sum_key": "amount", "group_key": "x"}))
        assert summed == [{"one": Decimal("3")}, {"two": Decimal("2")}]


# ---------------------------------------------------------------------------
# Decimal precision
# ---------------------------------------------------------------------------

class TestDecimalPrecision:
    """Verify that results are always ``Decimal`` and precision is kept."""

    def test_result_is_decimal(self):
        conf = _objconf(sum_key="amount")
        result = _parse([{"amount": 10}], conf)
        assert isinstance(result["sum"], Decimal)

    def test_string_decimal_precision(self):
        """String-encoded decimals preserve full precision."""
        conf = _objconf(sum_key="amount")
        stream = [{"amount": "0.1"}, {"amount": "0.2"}]
        result = _parse(stream, conf)
        # 0.1 + 0.2 as strings -> exact Decimal('0.3'), not float artefact
        assert result["sum"] == Decimal("0.3")

    def test_mixed_int_and_string_precision(self):
        conf = _objconf(sum_key="amount")
        stream = [{"amount": 1}, {"amount": "2.5"}, {"amount": 3}]
        result = _parse(stream, conf)
        assert result["sum"] == Decimal("6.5")
        assert isinstance(result["sum"], Decimal)

    def test_empty_stream_returns_decimal_zero(self):
        """An empty stream must yield ``Decimal('0')``, not ``int(0)``."""
        conf = _objconf(sum_key="amount")
        result = _parse([], conf)
        assert result["sum"] == Decimal("0")
        assert isinstance(result["sum"], Decimal)


# ---------------------------------------------------------------------------
# Null-value regression tests  (the core fix)
# ---------------------------------------------------------------------------

class TestNullValueHandling:
    """Regression tests: empty strings, None, missing keys must not crash."""

    def test_empty_string_skipped(self):
        """Items whose sum_key value is '' are silently skipped."""
        conf = _objconf(sum_key="amount")
        stream = [{"amount": 10}, {"amount": ""}, {"amount": 5}]
        result = _parse(stream, conf)
        assert result["sum"] == Decimal("15")

    def test_none_skipped(self):
        """Items whose sum_key value is None are silently skipped."""
        conf = _objconf(sum_key="amount")
        stream = [{"amount": 10}, {"amount": None}, {"amount": 5}]
        result = _parse(stream, conf)
        assert result["sum"] == Decimal("15")

    def test_missing_key_skipped(self):
        """Items that lack the sum_key entirely are silently skipped."""
        conf = _objconf(sum_key="amount")
        stream = [{"amount": 10}, {"other": 99}, {"amount": 5}]
        result = _parse(stream, conf)
        assert result["sum"] == Decimal("15")

    def test_whitespace_string_skipped(self):
        """Whitespace-only strings are treated as empty and skipped."""
        conf = _objconf(sum_key="amount")
        stream = [{"amount": 10}, {"amount": "   "}, {"amount": 5}]
        result = _parse(stream, conf)
        assert result["sum"] == Decimal("15")

    def test_mixed_valid_and_nullish(self):
        """A realistic mix of valid values and every nullish variant."""
        conf = _objconf(sum_key="amount")
        stream = [
            {"amount": 10},
            {"amount": ""},
            {"amount": None},
            {"other": 5},          # missing 'amount' key
            {"amount": "3.5"},
            {"amount": "  "},      # whitespace-only
        ]
        result = _parse(stream, conf)
        assert result["sum"] == Decimal("13.5")
        assert isinstance(result["sum"], Decimal)

    def test_all_nullish_returns_zero(self):
        """When every item is nullish the result is Decimal('0')."""
        conf = _objconf(sum_key="amount")
        stream = [
            {"amount": ""},
            {"amount": None},
            {"other": 5},
        ]
        result = _parse(stream, conf)
        assert result["sum"] == Decimal("0")
        assert isinstance(result["sum"], Decimal)

    def test_non_numeric_string_skipped(self):
        """Strings that cannot be parsed as numbers are skipped."""
        conf = _objconf(sum_key="amount")
        stream = [{"amount": 10}, {"amount": "N/A"}, {"amount": 5}]
        result = _parse(stream, conf)
        assert result["sum"] == Decimal("15")


# ---------------------------------------------------------------------------
# Grouped output with null values
# ---------------------------------------------------------------------------

class TestGroupedNullValueHandling:
    """Null values inside groups must not break grouped aggregation."""

    def test_grouped_with_nullish_values(self):
        conf = _objconf(sum_key="amount", group_key="x")
        stream = [
            {"amount": 2, "x": "one"},
            {"amount": "", "x": "one"},
            {"amount": None, "x": "one"},
            {"x": "two"},                  # missing 'amount'
            {"amount": 3, "x": "two"},
        ]
        summed = list(_parse(stream, conf))
        assert summed == [{"one": Decimal("2")}, {"two": Decimal("3")}]

    def test_grouped_all_nullish_group(self):
        """A group whose items are all nullish sums to Decimal('0')."""
        conf = _objconf(sum_key="amount", group_key="x")
        stream = [
            {"amount": 5, "x": "valid"},
            {"amount": None, "x": "empty"},
            {"amount": "", "x": "empty"},
        ]
        summed = list(_parse(stream, conf))
        assert summed == [
            {"empty": Decimal("0")},
            {"valid": Decimal("5")},
        ]

    def test_grouped_preserves_decimal_type(self):
        """Every group total must be a Decimal instance."""
        conf = _objconf(sum_key="amount", group_key="x")
        stream = [
            {"amount": 1, "x": "a"},
            {"amount": None, "x": "a"},
            {"amount": "2.5", "x": "b"},
        ]
        summed = list(_parse(stream, conf))
        for item in summed:
            for value in item.values():
                assert isinstance(value, Decimal)


# ---------------------------------------------------------------------------
# Pipe-level integration (end-to-end through the operator decorator)
# ---------------------------------------------------------------------------

class TestPipeIntegration:
    """Run the full ``pipe`` wrapper to catch decorator-level issues."""

    def test_pipe_with_nullish_values(self):
        stream = [
            {"amount": 10},
            {"amount": ""},
            {"amount": None},
            {"other": 5},
            {"amount": "3.5"},
        ]
        result = next(pipe(stream, conf={"sum_key": "amount"}))
        assert result == {"sum": Decimal("13.5")}

    def test_pipe_grouped_with_nullish(self):
        stream = [
            {"amount": 2, "x": "one"},
            {"amount": None, "x": "one"},
            {"amount": 3, "x": "two"},
        ]
        results = list(
            pipe(stream, conf={"sum_key": "amount", "group_key": "x"})
        )
        assert results == [
            {"one": Decimal("2")},
            {"two": Decimal("3")},
        ]

    def test_pipe_empty_stream(self):
        result = next(pipe([], conf={"sum_key": "amount"}))
        assert result == {"sum": Decimal("0")}
        assert isinstance(result["sum"], Decimal)
