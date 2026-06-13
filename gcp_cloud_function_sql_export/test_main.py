#!/usr/bin/env python
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#  Date: 2020-10-14 15:29:38 +0100 (Wed, 14 Oct 2020)
#
#  https://github.com/HariSekhon/DevOps-Python-tools
#
#  License: see accompanying Hari Sekhon LICENSE file
#
#  If you're using my code you're welcome to connect with me on LinkedIn
#  and optionally send me feedback to help steer this or other code I publish
#
#  https://www.linkedin.com/in/HariSekhon
#

"""

Unit tests for gcp_cloud_function_sql_export/main.py

These tests mock all GCP dependencies (credentials, SQL Admin API, HTTP) so they
can run anywhere without real GCP credentials or network access.

Run with:

    python -m pytest test_main.py -v

or equivalently:

    python -m unittest test_main -v

"""

import base64
import json
import os
import sys
import unittest

# ---------------------------------------------------------------------------
# Stub out heavy third-party GCP libraries before importing main.py so the
# tests never attempt real network calls or credential look-ups.
# ---------------------------------------------------------------------------
from unittest.mock import MagicMock, patch, call

# Pre-populate sys.modules so that main.py's top-level imports resolve to
# in-process mocks instead of requiring the real packages to be installed.
for _mod in ('httplib2', 'googleapiclient', 'googleapiclient.discovery',
             'googleapiclient.errors', 'oauth2client', 'oauth2client.client'):
    sys.modules.setdefault(_mod, MagicMock())

# Now we can safely import the module under test.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from main import main, _resolve_databases  # noqa: E402  pylint: disable=wrong-import-position


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_event(payload_dict):
    """Wrap a plain dict in the base64-encoded Pub/Sub event envelope."""
    return {
        'data': base64.b64encode(json.dumps(payload_dict).encode('utf-8')).decode('utf-8')
    }


# ---------------------------------------------------------------------------
# Tests for _resolve_databases()
# ---------------------------------------------------------------------------

class TestResolveDatabases(unittest.TestCase):
    """Pure-unit tests for the payload-parsing helper (no GCP mocks needed)."""

    def test_legacy_single_database(self):
        self.assertEqual(_resolve_databases({'database': 'mydb'}), ['mydb'])

    def test_new_databases_array(self):
        self.assertEqual(
            _resolve_databases({'databases': ['db1', 'db2', 'db3']}),
            ['db1', 'db2', 'db3'],
        )

    def test_databases_takes_precedence_over_database(self):
        """When both keys exist the explicit databases list wins."""
        result = _resolve_databases({
            'database': 'legacy_db',
            'databases': ['new_db1', 'new_db2'],
        })
        self.assertEqual(result, ['new_db1', 'new_db2'])

    def test_missing_both_raises_value_error(self):
        with self.assertRaises(ValueError):
            _resolve_databases({'project': 'p', 'instance': 'i', 'bucket': 'b'})

    def test_databases_not_a_list_raises_value_error(self):
        with self.assertRaises(ValueError):
            _resolve_databases({'databases': 'not_a_list'})

    def test_empty_databases_list_falls_back_to_database(self):
        """An empty databases list is falsy, so database should be used."""
        result = _resolve_databases({'databases': [], 'database': 'fallback_db'})
        self.assertEqual(result, ['fallback_db'])

    def test_empty_databases_and_no_database_raises(self):
        with self.assertRaises(ValueError):
            _resolve_databases({'databases': []})


# ---------------------------------------------------------------------------
# Tests for main() — full integration with mocked GCP services
# ---------------------------------------------------------------------------

class TestMainFunction(unittest.TestCase):
    """End-to-end tests for main() with all GCP calls mocked."""

    def setUp(self):
        """Build the mock object graph that stands in for the SQL Admin API."""
        # mock_execute is the terminal .execute() call on the export request
        self.mock_execute = MagicMock(return_value={'kind': 'sql#operation', 'name': 'op-1'})

        # mock_export_request is returned by service.instances().export(...)
        self.mock_export_request = MagicMock()
        self.mock_export_request.execute = self.mock_execute

        # mock_instances is returned by service.instances()
        self.mock_instances = MagicMock()
        self.mock_instances.export.return_value = self.mock_export_request

        # mock_service is the top-level resource returned by discovery.build()
        self.mock_service = MagicMock()
        self.mock_service.instances.return_value = self.mock_instances

        # Patchers for the three external touch-points inside main.py
        self.patcher_discovery = patch('main.discovery')
        self.patcher_credentials = patch('main.GoogleCredentials')

        self.mock_discovery = self.patcher_discovery.start()
        self.mock_credentials = self.patcher_credentials.start()

        self.mock_discovery.build.return_value = self.mock_service

    def tearDown(self):
        self.patcher_discovery.stop()
        self.patcher_credentials.stop()

    # -- single database (legacy) ------------------------------------------

    def test_single_database_legacy(self):
        payload = {
            'project': 'my-project',
            'instance': 'my-instance',
            'database': 'legacy_db',
            'bucket': 'my-bucket',
        }
        main(_make_event(payload), None)

        # Exactly one export call
        self.mock_instances.export.assert_called_once()
        export_kwargs = self.mock_instances.export.call_args
        body = export_kwargs[1]['body'] if 'body' in export_kwargs[1] else export_kwargs[0][0]

        # The request body must reference the single database
        self.assertEqual(body['exportContext']['databases'], ['legacy_db'])
        self.assertIn('legacy_db', body['exportContext']['uri'])
        self.assertIn('my-instance--legacy_db--', body['exportContext']['uri'])

    # -- multiple databases (new) ------------------------------------------

    def test_multiple_databases_array(self):
        payload = {
            'project': 'my-project',
            'instance': 'my-instance',
            'databases': ['db_alpha', 'db_beta', 'db_gamma'],
            'bucket': 'my-bucket',
        }
        main(_make_event(payload), None)

        # One export call per database
        self.assertEqual(self.mock_instances.export.call_count, 3)

        calls = self.mock_instances.export.call_args_list
        exported_dbs = []
        for c in calls:
            body = c[1]['body']
            exported_dbs.append(body['exportContext']['databases'][0])

        self.assertEqual(exported_dbs, ['db_alpha', 'db_beta', 'db_gamma'])

        # Each call must have a unique URI containing its own database name
        uris = [c[1]['body']['exportContext']['uri'] for c in calls]
        self.assertIn('my-instance--db_alpha--', uris[0])
        self.assertIn('my-instance--db_beta--', uris[1])
        self.assertIn('my-instance--db_gamma--', uris[2])

    # -- databases takes precedence ----------------------------------------

    def test_databases_precedence_over_database(self):
        payload = {
            'project': 'my-project',
            'instance': 'my-instance',
            'database': 'should_be_ignored',
            'databases': ['real_db1', 'real_db2'],
            'bucket': 'my-bucket',
        }
        main(_make_event(payload), None)

        self.assertEqual(self.mock_instances.export.call_count, 2)
        bodies = [c[1]['body'] for c in self.mock_instances.export.call_args_list]
        exported = [b['exportContext']['databases'][0] for b in bodies]
        self.assertEqual(exported, ['real_db1', 'real_db2'])
        self.assertNotIn('should_be_ignored', exported)

    # -- gs:// prefix stripping -------------------------------------------

    def test_bucket_gs_prefix_stripped(self):
        payload = {
            'project': 'my-project',
            'instance': 'my-instance',
            'database': 'mydb',
            'bucket': 'gs://my-bucket-with-prefix',
        }
        main(_make_event(payload), None)

        body = self.mock_instances.export.call_args[1]['body']
        uri = body['exportContext']['uri']
        # URI must start with gs:// exactly once, not gs://gs://
        self.assertTrue(uri.startswith('gs://my-bucket-with-prefix/'))
        self.assertNotIn('gs://gs://', uri)

    # -- HttpError on one DB doesn't abort the others ----------------------

    def test_http_error_does_not_stop_remaining_databases(self):
        # Make the second call raise HttpError; first and third should still proceed.
        from googleapiclient.errors import HttpError as _MockHttpError

        side_effects = [
            self.mock_execute(),            # first call succeeds
            _MockHttpError(MagicMock(status=503), b'service unavailable'),  # second call fails
            self.mock_execute(),            # third call succeeds
        ]
        self.mock_execute.side_effect = side_effects

        payload = {
            'project': 'my-project',
            'instance': 'my-instance',
            'databases': ['db_ok1', 'db_fail', 'db_ok2'],
            'bucket': 'my-bucket',
        }
        # Must not raise — the function catches HttpError per-database
        main(_make_event(payload), None)

        # All three export calls should have been attempted
        self.assertEqual(self.mock_instances.export.call_count, 3)

    # -- missing database fields raises ------------------------------------

    def test_missing_database_fields_raises(self):
        payload = {
            'project': 'my-project',
            'instance': 'my-instance',
            'bucket': 'my-bucket',
            # neither 'database' nor 'databases'
        }
        with self.assertRaises(ValueError):
            main(_make_event(payload), None)

    # -- export body shape -------------------------------------------------

    def test_export_body_structure(self):
        """Verify the exact structure of the SQL Admin API request body."""
        payload = {
            'project': 'my-project',
            'instance': 'my-instance',
            'database': 'schema_check_db',
            'bucket': 'my-bucket',
        }
        main(_make_event(payload), None)

        body = self.mock_instances.export.call_args[1]['body']
        ctx = body['exportContext']
        self.assertEqual(ctx['kind'], 'sql#exportContext')
        self.assertEqual(ctx['fileType'], 'SQL')
        self.assertEqual(ctx['databases'], ['schema_check_db'])
        self.assertTrue(ctx['uri'].endswith('.sql.gz'))

    # -- discovery.build called once regardless of DB count ---------------

    def test_discovery_build_called_once(self):
        payload = {
            'project': 'my-project',
            'instance': 'my-instance',
            'databases': ['db1', 'db2', 'db3', 'db4'],
            'bucket': 'my-bucket',
        }
        main(_make_event(payload), None)

        self.mock_discovery.build.assert_called_once_with(
            'sqladmin', 'v1beta4', http=unittest.mock.ANY, cache_discovery=False
        )
        # But export is called once per DB
        self.assertEqual(self.mock_instances.export.call_count, 4)


if __name__ == '__main__':
    unittest.main()
