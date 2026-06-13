#!/usr/bin/env python
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et

"""

Unit tests for the gcp_cloud_function_sql_export Cloud Function (main.py).

These tests are fully self-contained and do NOT talk to real GCP:

    - the googleapiclient / oauth2client / httplib2 libraries are faked in sys.modules before importing
      main, so the tests run without those packages installed and without any credentials
    - a fake Cloud SQL Admin service records the export requests instead of issuing them, so no network
      calls are made

Run with:

    python -m unittest discover -s gcp_cloud_function_sql_export/tests

or directly:

    python gcp_cloud_function_sql_export/tests/test_main.py

"""

from __future__ import print_function

import base64
import json
import os
import re
import sys
import types
import unittest

try:
    from unittest import mock
except ImportError:  # pragma: no cover - Python 2 fallback
    import mock


# ---------------------------------------------------------------------------
# Fake out the GCP client libraries so importing main needs no real GCP deps.
# ---------------------------------------------------------------------------

class FakeHttpError(Exception):
    """Stand-in for googleapiclient.errors.HttpError so main's except clause works without the real lib."""


def _install_fake_gcp_modules():
    """Register fake googleapiclient/oauth2client/httplib2 modules and return the fake discovery module."""
    googleapiclient = types.ModuleType('googleapiclient')

    discovery = types.ModuleType('googleapiclient.discovery')
    discovery.build = mock.MagicMock(name='discovery.build')

    errors = types.ModuleType('googleapiclient.errors')
    errors.HttpError = FakeHttpError

    googleapiclient.discovery = discovery
    googleapiclient.errors = errors

    oauth2client = types.ModuleType('oauth2client')
    oauth2client_client = types.ModuleType('oauth2client.client')
    oauth2client_client.GoogleCredentials = mock.MagicMock(name='GoogleCredentials')
    oauth2client.client = oauth2client_client

    httplib2 = types.ModuleType('httplib2')
    httplib2.Http = mock.MagicMock(name='Http')

    sys.modules.update({
        'googleapiclient': googleapiclient,
        'googleapiclient.discovery': discovery,
        'googleapiclient.errors': errors,
        'oauth2client': oauth2client,
        'oauth2client.client': oauth2client_client,
        'httplib2': httplib2,
    })
    return discovery


_FAKE_DISCOVERY = _install_fake_gcp_modules()

# import the function under test - its top-level GCP imports now resolve to the fakes installed above
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main  # noqa: E402  pylint: disable=wrong-import-position


# ---------------------------------------------------------------------------
# Fake Cloud SQL Admin service that records export requests instead of issuing them.
# ---------------------------------------------------------------------------

class FakeRequest(object):
    def __init__(self, response, error=None):
        self._response = response
        self._error = error

    def execute(self):
        if self._error is not None:
            raise self._error
        return self._response


class FakeInstances(object):
    def __init__(self, recorder, fail_databases):
        self._recorder = recorder
        self._fail_databases = fail_databases

    def export(self, project, instance, body):
        database = body['exportContext']['databases'][0]
        self._recorder.append({
            'project': project,
            'instance': instance,
            'body': body,
            'database': database,
        })
        if database in self._fail_databases:
            return FakeRequest(None, error=FakeHttpError("simulated failure for %s" % database))
        return FakeRequest({'name': 'operation-for-%s' % database, 'status': 'PENDING'})


class FakeService(object):
    """Records every export request so tests can assert one independent export per database."""

    def __init__(self, fail_databases=None):
        self.export_calls = []
        self._fail_databases = set(fail_databases or [])

    def instances(self):
        return FakeInstances(self.export_calls, self._fail_databases)


def make_event(payload):
    """Build a PubSub event dict with a base64-encoded JSON payload, like Cloud Scheduler sends."""
    encoded = base64.b64encode(json.dumps(payload).encode('utf-8')).decode('ascii')
    return {'data': encoded}


URI_RE = re.compile(r'^gs://[^/]+/backups/sql/[^/]+--[^/]+--\d{4}-\d{2}-\d{2}_\d{4}\.sql\.gz$')


class ParseDatabasesTest(unittest.TestCase):

    def test_single_database_field(self):
        self.assertEqual(main.parse_databases({'database': 'mydb'}), ['mydb'])

    def test_databases_list(self):
        self.assertEqual(main.parse_databases({'databases': ['a', 'b']}), ['a', 'b'])

    def test_order_is_preserved(self):
        self.assertEqual(main.parse_databases({'databases': ['z', 'a', 'm']}), ['z', 'a', 'm'])

    def test_database_and_databases_combined(self):
        result = main.parse_databases({'databases': ['a', 'b'], 'database': 'c'})
        self.assertEqual(result, ['a', 'b', 'c'])

    def test_duplicates_are_removed_preserving_order(self):
        result = main.parse_databases({'databases': ['a', 'b', 'a'], 'database': 'b'})
        self.assertEqual(result, ['a', 'b'])

    def test_empty_payload_raises(self):
        with self.assertRaises(KeyError):
            main.parse_databases({})

    def test_empty_databases_list_raises(self):
        with self.assertRaises(KeyError):
            main.parse_databases({'databases': []})

    def test_databases_wrong_type_raises(self):
        with self.assertRaises(TypeError):
            main.parse_databases({'databases': 'notalist'})


class BuildBackupUriTest(unittest.TestCase):

    def test_uri_format_is_deterministic(self):
        uri = main.build_backup_uri('mybucket', 'myinstance', 'mydb', '2020-01-02_0304')
        self.assertEqual(uri, 'gs://mybucket/backups/sql/myinstance--mydb--2020-01-02_0304.sql.gz')

    def test_distinct_database_gives_distinct_uri(self):
        uri_a = main.build_backup_uri('b', 'i', 'db_a', '2020-01-02_0304')
        uri_b = main.build_backup_uri('b', 'i', 'db_b', '2020-01-02_0304')
        self.assertNotEqual(uri_a, uri_b)
        self.assertIn('db_a', uri_a)
        self.assertIn('db_b', uri_b)


class BuildExportRequestBodyTest(unittest.TestCase):

    def test_body_structure(self):
        body = main.build_export_request_body('gs://b/x.sql.gz', 'mydb')
        self.assertEqual(body, {
            'exportContext': {
                'kind': 'sql#exportContext',
                'fileType': 'SQL',
                'uri': 'gs://b/x.sql.gz',
                'databases': ['mydb'],
            }
        })


class ExportDatabaseTest(unittest.TestCase):

    def test_returns_execute_response_and_records_request(self):
        service = FakeService()
        response = main.export_database(service, 'proj', 'inst', 'bucket', 'mydb', '2020-01-02_0304')
        self.assertEqual(response, {'name': 'operation-for-mydb', 'status': 'PENDING'})
        self.assertEqual(len(service.export_calls), 1)
        call = service.export_calls[0]
        self.assertEqual(call['project'], 'proj')
        self.assertEqual(call['instance'], 'inst')
        self.assertEqual(call['body']['exportContext']['databases'], ['mydb'])
        self.assertEqual(call['body']['exportContext']['uri'],
                         'gs://bucket/backups/sql/inst--mydb--2020-01-02_0304.sql.gz')

    def test_http_error_propagates(self):
        service = FakeService(fail_databases={'mydb'})
        with self.assertRaises(FakeHttpError):
            main.export_database(service, 'proj', 'inst', 'bucket', 'mydb', '2020-01-02_0304')


class MainTest(unittest.TestCase):

    def setUp(self):
        self.service = FakeService()
        _FAKE_DISCOVERY.build.reset_mock()
        _FAKE_DISCOVERY.build.return_value = self.service

    def _databases_exported(self):
        return [call['database'] for call in self.service.export_calls]

    def test_legacy_single_database(self):
        event = make_event({
            'project': 'proj',
            'instance': 'inst',
            'database': 'onlydb',
            'bucket': 'mybucket',
        })
        main.main(event, None)
        self.assertEqual(self._databases_exported(), ['onlydb'])
        uri = self.service.export_calls[0]['body']['exportContext']['uri']
        self.assertTrue(URI_RE.match(uri), uri)
        self.assertIn('inst--onlydb--', uri)

    def test_multiple_databases_each_exported_independently(self):
        event = make_event({
            'project': 'proj',
            'instance': 'inst',
            'databases': ['db1', 'db2', 'db3'],
            'bucket': 'mybucket',
        })
        main.main(event, None)
        self.assertEqual(self._databases_exported(), ['db1', 'db2', 'db3'])
        # each database gets its own distinct export object / file
        uris = [call['body']['exportContext']['uri'] for call in self.service.export_calls]
        self.assertEqual(len(set(uris)), 3)
        for call in self.service.export_calls:
            self.assertEqual(call['body']['exportContext']['databases'],
                             [call['database']])

    def test_combined_database_and_databases_deduplicated(self):
        event = make_event({
            'project': 'proj',
            'instance': 'inst',
            'databases': ['db1', 'db2'],
            'database': 'db1',
            'bucket': 'mybucket',
        })
        main.main(event, None)
        self.assertEqual(self._databases_exported(), ['db1', 'db2'])

    def test_one_failure_does_not_stop_the_others(self):
        self.service = FakeService(fail_databases={'db2'})
        _FAKE_DISCOVERY.build.return_value = self.service
        event = make_event({
            'project': 'proj',
            'instance': 'inst',
            'databases': ['db1', 'db2', 'db3'],
            'bucket': 'mybucket',
        })
        # must not raise even though db2's export fails
        main.main(event, None)
        # all three were still attempted
        self.assertEqual(self._databases_exported(), ['db1', 'db2', 'db3'])

    def test_bucket_gs_prefix_is_stripped(self):
        event = make_event({
            'project': 'proj',
            'instance': 'inst',
            'database': 'db1',
            'bucket': 'gs://mybucket',
        })
        main.main(event, None)
        uri = self.service.export_calls[0]['body']['exportContext']['uri']
        self.assertTrue(uri.startswith('gs://mybucket/backups/sql/'), uri)


if __name__ == '__main__':
    unittest.main()
