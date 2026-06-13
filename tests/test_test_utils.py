# Copyright 2024 MongoDB, Inc.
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

"""Tests the mongo-orchestration cleanup helpers in test_utils.py."""
import sys

sys.path[0:0] = [""]  # noqa

from unittest import mock

from mongo_connector.test_utils import _mo_url, kill_all
from tests import unittest


class TestKillAll(unittest.TestCase):
    """Verify kill_all() tears down every mongo-orchestration resource.

    kill_all is registered with atexit to clean up the sharded clusters,
    replica sets, and servers created during a test run. A typo in any of
    the resource paths means the corresponding DELETE silently hits the
    wrong URL and the resource is leaked, which is exactly what was
    happening for replica sets.
    """

    def setUp(self):
        patcher = mock.patch("mongo_connector.test_utils.requests")
        self.mock_requests = patcher.start()
        self.addCleanup(patcher.stop)
        self.mock_requests.get.side_effect = self._fake_get

    def _fake_get(self, url, *args, **kwargs):
        """Return canned list responses for the three list endpoints.

        Any GET to an unexpected URL fails the test, so this also guards
        against the list endpoints themselves being misspelled.
        """
        responses = {
            _mo_url("sharded_clusters"): {
                "sharded_clusters": [{"id": "cluster-0"}, {"id": "cluster-1"}]
            },
            _mo_url("replica_sets"): {
                "replica_sets": [{"id": "rs-0"}, {"id": "rs-1"}]
            },
            _mo_url("servers"): {"servers": [{"id": "server-0"}]},
        }
        try:
            payload = responses[url]
        except KeyError:
            raise AssertionError("unexpected GET to %r" % (url,))
        response = mock.Mock()
        response.json.return_value = payload
        return response

    def _delete_urls(self):
        return [call[0][0] for call in self.mock_requests.delete.call_args_list]

    def test_kill_all_deletes_every_resource_at_correct_url(self):
        """clusters, replica sets, and servers each DELETE the right URL."""
        kill_all()

        expected_urls = [
            _mo_url("sharded_clusters", "cluster-0"),
            _mo_url("sharded_clusters", "cluster-1"),
            _mo_url("replica_sets", "rs-0"),
            _mo_url("replica_sets", "rs-1"),
            _mo_url("servers", "server-0"),
        ]
        self.assertEqual(sorted(self._delete_urls()), sorted(expected_urls))

    def test_kill_all_uses_replica_sets_path(self):
        """Regression: replica sets must DELETE /replica_sets/, not /relica_sets/."""
        kill_all()

        delete_urls = self._delete_urls()
        self.assertIn(_mo_url("replica_sets", "rs-0"), delete_urls)
        self.assertIn(_mo_url("replica_sets", "rs-1"), delete_urls)
        for url in delete_urls:
            self.assertNotIn("relica_sets", url)


if __name__ == "__main__":

    unittest.main()
