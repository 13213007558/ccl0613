# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
tests.test_sort
~~~~~~~~~~~~~~~

Regression tests for the sort pipe, especially missing sort_key handling.
"""
from riko.modules.sort import pipe


class TestSortMissingKeys(object):
    """Regression: sort must not crash when items lack the sort_key field."""

    def test_missing_key_string_values(self):
        """Items without the sort_key among string values must not raise
        TypeError from mixed int/str comparison (the original Python 3 bug).
        """
        items = [
            {"title": "banana"},
            {"title": "apple"},
            {"other": "no title here"},
            {"title": "cherry"},
        ]
        rule = {"sort_key": "title"}
        result = list(pipe(items, conf={"rule": rule}))

        # Items with a title come first (sorted), missing-key item goes last
        titles = [i.get("title") for i in result]
        assert titles[:3] == ["apple", "banana", "cherry"]
        assert "title" not in result[-1]

    def test_missing_key_all_missing(self):
        """When every item lacks the sort_key, sort must still succeed and
        preserve the original order (stable sort on equal keys).
        """
        items = [{"a": 1}, {"a": 2}, {"a": 3}]
        rule = {"sort_key": "b"}
        result = list(pipe(items, conf={"rule": rule}))
        assert result == items

    def test_missing_key_with_date_type(self):
        """Sorting by a date-like string field where some items lack the key
        must not crash from comparing strings with the default int 0.
        """
        items = [
            {"pubDate": "2024-03-01"},
            {"pubDate": "2024-01-15"},
            {"title": "no date"},
            {"pubDate": "2024-06-10"},
        ]
        rule = {"sort_key": "pubDate"}
        result = list(pipe(items, conf={"rule": rule}))

        dates = [i.get("pubDate") for i in result if "pubDate" in i]
        assert dates == ["2024-01-15", "2024-03-01", "2024-06-10"]
        # Item without pubDate is placed after all dated items
        assert "pubDate" not in result[-1]

    def test_desc_with_missing_keys(self):
        """Descending sort must still work when some items lack the key.
        Present values are sorted in reverse; missing-key items come after.
        """
        items = [
            {"rank": 3},
            {"rank": 1},
            {"name": "no rank"},
            {"rank": 2},
        ]
        rule = {"sort_key": "rank", "sort_dir": "desc"}
        result = list(pipe(items, conf={"rule": rule}))

        ranks = [i.get("rank") for i in result if "rank" in i]
        assert ranks == [3, 2, 1]
        assert "rank" not in result[-1]

    def test_asc_with_missing_keys(self):
        """Ascending sort with missing keys: present values first, missing last."""
        items = [
            {"rank": 3},
            {"rank": 1},
            {"name": "no rank"},
            {"rank": 2},
        ]
        rule = {"sort_key": "rank", "sort_dir": "asc"}
        result = list(pipe(items, conf={"rule": rule}))

        ranks = [i.get("rank") for i in result if "rank" in i]
        assert ranks == [1, 2, 3]
        assert "rank" not in result[-1]

    def test_multi_level_sort_with_missing_keys(self):
        """Multi-level sort must handle items missing one or both keys.

        With reduce-based multi-level sort, each pass is a full stable sort.
        The second pass (rank) preserves relative order from the first pass
        (group) when ranks are equal, and fully reorders when ranks differ.
        """
        items = [
            {"group": "B", "rank": 2},
            {"group": "A", "rank": 1},
            {"group": "B"},                        # missing rank
            {"group": "A", "rank": 3},
            {"rank": 5},                            # missing group
            {"group": "A", "rank": 2},
        ]
        rules = [
            {"sort_key": "group", "sort_dir": "asc"},
            {"sort_key": "rank", "sort_dir": "asc"},
        ]
        result = list(pipe(items, conf={"rule": rules}))

        # After pass 1 (group asc): A-items, B-items, missing-group
        # After pass 2 (rank asc, stable): sorted by rank, ties keep group order
        assert result[0] == {"group": "A", "rank": 1}
        assert result[1] == {"group": "A", "rank": 2}
        # B-rank2 precedes A-rank3 because rank 2 < 3 (different keys, no tie)
        assert result[2] == {"group": "B", "rank": 2}
        assert result[3] == {"group": "A", "rank": 3}
        # Missing-group item (rank 5) and missing-rank item (group B) last
        assert result[4] == {"rank": 5}
        assert result[5] == {"group": "B"}

    def test_nan_values_sorted_last(self):
        """NaN float values must be treated as missing and sorted last."""
        items = [
            {"score": 3.0},
            {"score": float("nan")},
            {"score": 1.0},
            {"score": 2.0},
        ]
        rule = {"sort_key": "score", "type": "float"}
        result = list(pipe(items, conf={"rule": rule}))

        scores = [i["score"] for i in result]
        # Non-NaN values sorted ascending, NaN at end
        assert scores[:3] == [1.0, 2.0, 3.0]
        import math
        assert math.isnan(scores[3])

    def test_existing_behavior_preserved(self):
        """All items have the key: sort result must be identical to before."""
        items = [{"content": "b"}, {"content": "a"}, {"content": "c"}]
        result = list(pipe(items))
        assert result == [{"content": "a"}, {"content": "b"}, {"content": "c"}]

    def test_numeric_sort_preserved(self):
        """Numeric sort with all keys present must work as before."""
        items = [{"val": 3}, {"val": 1}, {"val": 2}]
        rule = {"sort_key": "val", "sort_dir": "desc"}
        result = list(pipe(items, conf={"rule": rule}))
        assert [i["val"] for i in result] == [3, 2, 1]

    def test_multiple_missing_items_stable(self):
        """Multiple items missing the key must retain their relative order
        (Python sorted() is stable, so equal keys keep original order).
        """
        items = [
            {"id": 1, "name": "c"},
            {"id": 2},           # missing
            {"id": 3, "name": "a"},
            {"id": 4},           # missing
            {"id": 5, "name": "b"},
            {"id": 6},           # missing
        ]
        rule = {"sort_key": "name"}
        result = list(pipe(items, conf={"rule": rule}))

        # Named items sorted, then unnamed items in original order
        named = [i for i in result if "name" in i]
        unnamed = [i for i in result if "name" not in i]
        assert [i["name"] for i in named] == ["a", "b", "c"]
        assert [i["id"] for i in unnamed] == [2, 4, 6]
