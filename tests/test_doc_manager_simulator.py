"""Unit tests for DocManagerSimulator search()."""

import sys

sys.path[0:0] = [""]  # noqa

from mongo_connector.doc_managers.doc_manager_simulator import DocManager
from tests import unittest


class TestDocManagerSimulatorSearch(unittest.TestCase):
    """Tests for the search() time-window filtering logic."""

    def setUp(self):
        self.dm = DocManager()
        # Insert documents with well-separated timestamps: 10, 20, 30, 40, 50
        for ts in (10, 20, 30, 40, 50):
            self.dm.upsert({"_id": "doc_%d" % ts}, "test.ns", ts)

    def _search_ids(self, start_ts, end_ts):
        return sorted(r["_id"] for r in self.dm.search(start_ts, end_ts))

    def test_window_interior(self):
        """Documents strictly inside the window are returned."""
        self.assertEqual(self._search_ids(15, 45), ["doc_20", "doc_30", "doc_40"])

    def test_window_exterior_excluded(self):
        """Documents strictly outside the window are NOT returned."""
        results = self._search_ids(25, 35)
        self.assertNotIn("doc_10", results)
        self.assertNotIn("doc_20", results)
        self.assertNotIn("doc_40", results)
        self.assertNotIn("doc_50", results)
        self.assertEqual(results, ["doc_30"])

    def test_boundary_start(self):
        """A document whose ts equals start_ts IS included."""
        self.assertIn("doc_20", self._search_ids(20, 30))

    def test_boundary_end(self):
        """A document whose ts equals end_ts IS included."""
        self.assertIn("doc_40", self._search_ids(30, 40))

    def test_both_boundaries(self):
        """Documents at both boundaries are included."""
        self.assertEqual(self._search_ids(20, 40), ["doc_20", "doc_30", "doc_40"])

    def test_empty_window(self):
        """A window that contains no documents returns nothing."""
        self.assertEqual(self._search_ids(11, 19), [])

    def test_window_before_all_docs(self):
        """A window entirely before all documents returns nothing."""
        self.assertEqual(self._search_ids(1, 9), [])

    def test_window_after_all_docs(self):
        """A window entirely after all documents returns nothing."""
        self.assertEqual(self._search_ids(51, 100), [])

    def test_single_point_window(self):
        """start_ts == end_ts returns only the document at that exact ts."""
        self.assertEqual(self._search_ids(30, 30), ["doc_30"])

    def test_single_point_window_no_match(self):
        """start_ts == end_ts with no matching document returns nothing."""
        self.assertEqual(self._search_ids(25, 25), [])


if __name__ == "__main__":
    unittest.main()
