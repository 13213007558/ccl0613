#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Mock API tests for ambari_trigger_service_checks.py
#

"""

Mock API tests for ambari_trigger_service_checks.py

Verifies the --dry-run / preview mode: the tool still performs read-only discovery
(cluster + services) and argument validation, but does NOT submit any service check
trigger (POST) or cancel (PUT) requests to Ambari.

The harisekhon library (the pylib git submodule) is not available in this checkout, so we
inject lightweight stub modules into sys.modules before importing the script under test, then
mock the requests HTTP layer. This keeps the test self-contained, deterministic and offline.

Run with:

    python3 -m pytest tests/test_ambari_trigger_service_checks.py -v

or:

    python3 -m unittest tests.test_ambari_trigger_service_checks -v

"""

from __future__ import absolute_import
from __future__ import print_function

import io
import json
import logging
import os
import re
import sys
import types
import unittest
from contextlib import redirect_stdout

try:
    from unittest import mock
except ImportError:
    import mock  # type: ignore

srcdir = os.path.abspath(os.path.dirname(__file__))
rootdir = os.path.dirname(srcdir)
if rootdir not in sys.path:
    sys.path.insert(0, rootdir)


# ---------------------------------------------------------------------------
# Exceptions used by the harisekhon stubs (let tests assert on them)
# ---------------------------------------------------------------------------
class DieError(Exception):
    """Raised by the stubbed die() to simulate harisekhon.utils.die exiting."""


class CodeError(Exception):
    """Raised by the stubbed code_error()."""


class UsageError(Exception):
    """Raised by the stubbed CLI.usage()."""


# ---------------------------------------------------------------------------
# Stub out the harisekhon library so the script can be imported without pylib
# ---------------------------------------------------------------------------
def _install_harisekhon_stubs():
    harisekhon = types.ModuleType('harisekhon')
    utils = types.ModuleType('harisekhon.utils')

    stub_log = logging.getLogger('ambari_trigger_service_checks_test')
    # keep the DEBUG-only code paths in the script switched off and quiet
    stub_log.setLevel(logging.WARNING)

    def die(msg):
        raise DieError(str(msg))

    def code_error(msg):
        raise CodeError(str(msg))

    def support_msg_api():
        return ''

    def isInt(arg):
        try:
            int(str(arg))
            return True
        except (ValueError, TypeError):
            return False

    def isList(arg):
        return isinstance(arg, list)

    def jsonpp(arg):
        if isinstance(arg, str):
            return arg
        return json.dumps(arg)

    def _noop_validate(*_args, **_kwargs):
        return True

    utils.log = stub_log
    utils.die = die
    utils.code_error = code_error
    utils.support_msg_api = support_msg_api
    utils.isInt = isInt
    utils.isList = isList
    utils.jsonpp = jsonpp
    utils.validate_host = _noop_validate
    utils.validate_port = _noop_validate
    utils.validate_user = _noop_validate
    utils.validate_password = _noop_validate
    utils.validate_chars = _noop_validate

    class CLI(object):
        def __init__(self):
            self.verbose = 0
            self.timeout = None

        def no_args(self):
            pass

        def usage(self, msg=''):
            raise UsageError(msg)

        def main(self):  # pragma: no cover - not exercised
            pass

        # option registration is not exercised in these tests
        def add_opt(self, *args, **kwargs):
            pass

        def add_hostoption(self, *args, **kwargs):
            pass

        def add_useroption(self, *args, **kwargs):
            pass

        def add_quietoption(self, *args, **kwargs):
            pass

        def get_opt(self, name):  # pragma: no cover - overridden per test
            return None

    harisekhon.CLI = CLI
    harisekhon.utils = utils
    sys.modules['harisekhon'] = harisekhon
    sys.modules['harisekhon.utils'] = utils


_install_harisekhon_stubs()

# import the script under test only after the stubs are in place
import ambari_trigger_service_checks as atsc  # noqa: E402  pylint: disable=wrong-import-position


# ---------------------------------------------------------------------------
# Helpers: fake HTTP responses and a configured instance
# ---------------------------------------------------------------------------
CLUSTER = 'mycluster'

# request_id -> request_context returned by the mocked /requests/<id> endpoint.
# 41 matches the "Service Check" filter, 42 does not.
REQUEST_CONTEXTS = {
    41: 'HDFS Service Check (batch 1 of 1)',
    42: 'Restart all components',
}


def make_response(payload, status=200):
    resp = mock.Mock()
    resp.status_code = status
    resp.reason = 'OK'
    resp.headers = {}
    if isinstance(payload, str):
        resp.text = payload
        try:
            resp.json.return_value = json.loads(payload)
        except ValueError:
            resp.json.return_value = {}
    else:
        resp.text = json.dumps(payload)
        resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    return resp


def fake_get(url, **_kwargs):
    # order matters: match the most specific path first
    if re.search(r'/requests/\d+$', url):
        request_id = int(url.rstrip('/').split('/')[-1])
        context = REQUEST_CONTEXTS.get(request_id, 'Unknown operation')
        return make_response({'Requests': {'request_context': context}})
    if url.endswith('/requests'):
        return make_response({'items': [
            {'Requests': {'cluster_name': CLUSTER, 'id': 41}},
            {'Requests': {'cluster_name': CLUSTER, 'id': 42}},
        ]})
    if url.endswith('/clusters'):
        return make_response({'items': [
            {'Clusters': {'cluster_name': CLUSTER}},
        ]})
    if url.endswith('/services'):
        return make_response({'items': [
            {'ServiceInfo': {'service_name': 'HDFS'}},
            {'ServiceInfo': {'service_name': 'YARN'}},
            {'ServiceInfo': {'service_name': 'ZOOKEEPER'}},
        ]})
    raise AssertionError('unexpected GET url in test: {0}'.format(url))


DEFAULT_OPTIONS = {
    'host': 'localhost',
    'port': 8080,
    'user': 'admin',
    'password': 'testpass',
    'cluster': None,
    'wait': False,
    'ssl': False,
    'all': False,
    'services': None,
    'cancel': False,
    'dry_run': False,
    'list_clusters': False,
    'list_services': False,
}


def make_obj(**overrides):
    options = dict(DEFAULT_OPTIONS)
    options.update(overrides)
    obj = atsc.AmbariTriggerServiceChecks()
    obj.verbose = 1
    # replace the option lookup with our controlled dict (returns None for unknown opts)
    obj.get_opt = options.get
    obj.process_args()
    return obj


def patch_http():
    """Patch the script's requests.get/post/put, leaving requests.exceptions intact."""
    return (
        mock.patch.object(atsc.requests, 'get', side_effect=fake_get),
        mock.patch.object(atsc.requests, 'post'),
        mock.patch.object(atsc.requests, 'put'),
    )


class DryRunTestCase(unittest.TestCase):

    def test_dry_run_all_does_not_submit(self):
        get_p, post_p, put_p = patch_http()
        with get_p as mock_get, post_p as mock_post, put_p as mock_put:
            obj = make_obj(all=True, dry_run=True)
            buf = io.StringIO()
            with redirect_stdout(buf):
                obj.run()
            out = buf.getvalue()

        # discovery happened (cluster + services were fetched read-only)
        self.assertTrue(mock_get.called)
        get_urls = [call[0][0] for call in mock_get.call_args_list]
        self.assertTrue(any(u.endswith('/clusters') for u in get_urls))
        self.assertTrue(any(u.endswith('/services') for u in get_urls))
        # but nothing was submitted
        mock_post.assert_not_called()
        mock_put.assert_not_called()
        # the preview lists the services that would be checked
        for service in ('HDFS', 'YARN', 'ZOOKEEPER'):
            self.assertIn(service, out)

    def test_normal_all_submits(self):
        schedule_href = ('http://localhost:8080/api/v1/clusters/{0}/request_schedules/42'
                         .format(CLUSTER))
        get_p, post_p, put_p = patch_http()
        with get_p, post_p as mock_post, put_p as mock_put:
            mock_post.return_value = make_response({
                'resources': [{
                    'RequestSchedule': {'id': 42},
                    'href': schedule_href,
                }],
            })
            obj = make_obj(all=True, dry_run=False)
            obj.run()

        mock_post.assert_called_once()
        posted_url = mock_post.call_args[0][0]
        self.assertTrue(posted_url.endswith('/request_schedules'))
        posted_data = mock_post.call_args[1]['data']
        # all three services scheduled, including the irregular ZOOKEEPER command name
        self.assertIn('HDFS_SERVICE_CHECK', posted_data)
        self.assertIn('YARN_SERVICE_CHECK', posted_data)
        self.assertIn('ZOOKEEPER_QUORUM_SERVICE_CHECK', posted_data)
        mock_put.assert_not_called()

    def test_dry_run_cancel_does_not_put(self):
        get_p, post_p, put_p = patch_http()
        with get_p as mock_get, post_p as mock_post, put_p as mock_put:
            obj = make_obj(cancel=True, dry_run=True)
            obj.run()

        # it still discovered the pending requests (read-only GET)
        get_urls = [call[0][0] for call in mock_get.call_args_list]
        self.assertTrue(any(u.endswith('/requests') for u in get_urls))
        # but issued no cancel (PUT) and no trigger (POST)
        mock_put.assert_not_called()
        mock_post.assert_not_called()

    def test_normal_cancel_puts(self):
        get_p, post_p, put_p = patch_http()
        with get_p, post_p as mock_post, put_p as mock_put:
            mock_put.return_value = make_response({})
            obj = make_obj(cancel=True, dry_run=False)
            obj.run()

        # only the request whose context contains "Service Check" (id 41) is cancelled
        mock_put.assert_called_once()
        put_url = mock_put.call_args[0][0]
        self.assertTrue(put_url.endswith('/requests/41'))
        mock_post.assert_not_called()

    def test_dry_run_services_validates_invalid_service(self):
        get_p, post_p, put_p = patch_http()
        with get_p, post_p as mock_post, put_p as mock_put:
            obj = make_obj(services='HDFS,NOPE', dry_run=True)
            # validation still runs in dry-run: an unknown service must be rejected
            with self.assertRaises(DieError):
                obj.run()

        mock_post.assert_not_called()
        mock_put.assert_not_called()


if __name__ == '__main__':
    unittest.main()
