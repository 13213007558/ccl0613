# Copyright 2013-2014 MongoDB, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Unit tests for the doc manager simulator."""

import sys

sys.path[0:0] = [""]  # noqa

from mongo_connector.doc_managers.doc_manager_simulator import DocManager

from tests import unittest


class TestDocManagerSimulatorSearch(unittest.TestCase):
    """Tests for DocManager.search timestamp-window filtering.

    search() is used by rollbacks to fetch documents whose timestamp falls
    within [start_ts, end_ts] (inclusive on both ends, matching the MongoDB
    doc manager's ``{"_ts": {"$gte": start_ts, "$lte": end_ts}}`` query).
    """

    def setUp(self):
        self.docman = DocManager()
        # _id is set equal to the timestamp so results are easy to identify.
        # Timestamps span: below window, lower boundary, inside, upper
        # boundary, and above window for a window of [10, 20].
        for ts in (5, 10, 15, 20, 25):
            self.docman.upsert({"_id": ts}, "test.test", ts)

    def _search_ts(self, start_ts, end_ts):
        return set(d["_ts"] for d in self.docman.search(start_ts, end_ts))

    def test_search_includes_inside_and_boundaries(self):
        # Lower boundary (10), inside (15), and upper boundary (20) are kept.
        self.assertEqual(self._search_ts(10, 20), {10, 15, 20})

    def test_search_excludes_outside_window(self):
        # Documents on either side of the window must not be returned. This is
        # the regression guard: the previous ``ts <= end_ts or ts >= start_ts``
        # logic yielded every document regardless of the window.
        results = self._search_ts(10, 20)
        self.assertNotIn(5, results)
        self.assertNotIn(25, results)

    def test_search_single_point_window(self):
        # A zero-width window matches only the document at that exact ts.
        self.assertEqual(self._search_ts(15, 15), {15})

    def test_search_empty_window(self):
        # A window that contains no documents returns nothing.
        self.assertEqual(self._search_ts(11, 14), set())


if __name__ == "__main__":
    unittest.main()
