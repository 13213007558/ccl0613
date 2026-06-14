# Copyright 2015 MongoDB, Inc.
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

"""Tests for the atexit cleanup logic in test_utils.kill_all."""

import sys

sys.path[0:0] = [""]  # noqa

from unittest import mock

from mongo_connector import test_utils
from tests import unittest


class TestKillAll(unittest.TestCase):
    """Verify kill_all sends DELETE to the correct URLs for every resource."""

    @mock.patch("mongo_connector.test_utils.requests.delete")
    @mock.patch("mongo_connector.test_utils.requests.get")
    def test_kill_all_deletes_clusters(self, mock_get, mock_delete):
        mock_get.side_effect = [
            mock.MagicMock(
                json=lambda: {"sharded_clusters": [{"id": "cluster-1"}]}
            ),
            mock.MagicMock(json=lambda: {"replica_sets": []}),
            mock.MagicMock(json=lambda: {"servers": []}),
        ]

        test_utils.kill_all()

        mock_delete.assert_called_once_with(
            "http://" + test_utils._mo_address + "/sharded_clusters/cluster-1"
        )

    @mock.patch("mongo_connector.test_utils.requests.delete")
    @mock.patch("mongo_connector.test_utils.requests.get")
    def test_kill_all_deletes_replica_sets(self, mock_get, mock_delete):
        mock_get.side_effect = [
            mock.MagicMock(json=lambda: {"sharded_clusters": []}),
            mock.MagicMock(
                json=lambda: {"replica_sets": [{"id": "rs-1"}, {"id": "rs-2"}]}
            ),
            mock.MagicMock(json=lambda: {"servers": []}),
        ]

        test_utils.kill_all()

        expected_calls = [
            mock.call(
                "http://" + test_utils._mo_address + "/replica_sets/rs-1"
            ),
            mock.call(
                "http://" + test_utils._mo_address + "/replica_sets/rs-2"
            ),
        ]
        mock_delete.assert_has_calls(expected_calls, any_order=False)
        self.assertEqual(mock_delete.call_count, 2)

    @mock.patch("mongo_connector.test_utils.requests.delete")
    @mock.patch("mongo_connector.test_utils.requests.get")
    def test_kill_all_deletes_servers(self, mock_get, mock_delete):
        mock_get.side_effect = [
            mock.MagicMock(json=lambda: {"sharded_clusters": []}),
            mock.MagicMock(json=lambda: {"replica_sets": []}),
            mock.MagicMock(json=lambda: {"servers": [{"id": "srv-1"}]}),
        ]

        test_utils.kill_all()

        mock_delete.assert_called_once_with(
            "http://" + test_utils._mo_address + "/servers/srv-1"
        )

    @mock.patch("mongo_connector.test_utils.requests.delete")
    @mock.patch("mongo_connector.test_utils.requests.get")
    def test_kill_all_deletes_all_resource_types(self, mock_get, mock_delete):
        mock_get.side_effect = [
            mock.MagicMock(
                json=lambda: {"sharded_clusters": [{"id": "cluster-a"}]}
            ),
            mock.MagicMock(
                json=lambda: {"replica_sets": [{"id": "rs-a"}]}
            ),
            mock.MagicMock(
                json=lambda: {"servers": [{"id": "srv-a"}, {"id": "srv-b"}]}
            ),
        ]

        test_utils.kill_all()

        base = "http://" + test_utils._mo_address
        expected_calls = [
            mock.call(base + "/sharded_clusters/cluster-a"),
            mock.call(base + "/replica_sets/rs-a"),
            mock.call(base + "/servers/srv-a"),
            mock.call(base + "/servers/srv-b"),
        ]
        mock_delete.assert_has_calls(expected_calls, any_order=False)
        self.assertEqual(mock_delete.call_count, 4)

    @mock.patch("mongo_connector.test_utils.requests.delete")
    @mock.patch("mongo_connector.test_utils.requests.get")
    def test_kill_all_no_resources(self, mock_get, mock_delete):
        mock_get.side_effect = [
            mock.MagicMock(json=lambda: {"sharded_clusters": []}),
            mock.MagicMock(json=lambda: {"replica_sets": []}),
            mock.MagicMock(json=lambda: {"servers": []}),
        ]

        test_utils.kill_all()

        mock_delete.assert_not_called()

    @mock.patch("mongo_connector.test_utils.requests.delete")
    @mock.patch("mongo_connector.test_utils.requests.get")
    def test_kill_all_uses_correct_replica_sets_path(self, mock_get, mock_delete):
        """Regression test: the DELETE URL must contain 'replica_sets',
        not the misspelled 'relica_sets'.
        """
        mock_get.side_effect = [
            mock.MagicMock(json=lambda: {"sharded_clusters": []}),
            mock.MagicMock(
                json=lambda: {"replica_sets": [{"id": "rs-typo"}]}
            ),
            mock.MagicMock(json=lambda: {"servers": []}),
        ]

        test_utils.kill_all()

        delete_url = mock_delete.call_args[0][0]
        self.assertIn("/replica_sets/", delete_url)
        self.assertNotIn("relica_sets", delete_url)


if __name__ == "__main__":
    unittest.main()
