#!/usr/bin/env python
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Local unit tests for the GCF proxy function (main.py).
#
#  These run without Flask or any network access - the request object is faked and
#  requests.get is mocked - so they can be run locally with:
#
#      python3 -m unittest          # from within this directory
#      python3 -m pytest test_main.py
#      ./test_main.py
#

from __future__ import print_function

import json
import os
import sys
import unittest

try:
    from unittest import mock
except ImportError:  # Python 2 fallback
    import mock

# make `import main` work regardless of how/where the test runner is invoked from
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import main  # noqa: E402  pylint: disable=wrong-import-position

# sentinel meaning "do not set ALLOWED_HOSTS at all" (unset env var)
NOT_SET = object()


class FakeRequest(object):
    """Minimal stand-in for a flask.Request - main() only reads request.data (bytes)."""

    def __init__(self, data):
        if isinstance(data, str):
            data = data.encode('utf-8')
        self.data = data


def make_request(body):
    if isinstance(body, (dict, list)):
        body = json.dumps(body)
    return FakeRequest(body)


class ProxyAllowlistTest(unittest.TestCase):

    def _run(self, body, allowed_hosts=NOT_SET):
        """Invoke main.main() with the given JSON body and ALLOWED_HOSTS env value.

        Returns a (result, mock_get) tuple. requests.get is always mocked to return
        200/OK/'BODY' so no real network call is made.
        """
        if allowed_hosts is NOT_SET:
            env, clear = {}, True
        else:
            env, clear = {'ALLOWED_HOSTS': allowed_hosts}, False
        with mock.patch.dict(os.environ, env, clear=clear):
            with mock.patch('main.requests.get') as mock_get:
                mock_get.return_value = mock.Mock(status_code=200, reason='OK', text='BODY')
                result = main.main(make_request(body))
        return result, mock_get

    # ---- allowed requests preserve the original success response format ----

    def test_allowed_host_returns_formatted_response(self):
        result, mock_get = self._run({'url': 'http://ifconfig.co/json'}, 'ifconfig.co')
        self.assertEqual(result, '200 OK\n\nBODY')
        mock_get.assert_called_once_with('http://ifconfig.co/json')

    def test_scheme_is_defaulted_to_http(self):
        result, mock_get = self._run({'url': 'ifconfig.co/json'}, 'ifconfig.co')
        self.assertEqual(result, '200 OK\n\nBODY')
        mock_get.assert_called_once_with('http://ifconfig.co/json')

    def test_port_is_ignored_when_matching_host(self):
        result, mock_get = self._run({'url': 'http://ifconfig.co:8080/json'}, 'ifconfig.co')
        self.assertEqual(result, '200 OK\n\nBODY')
        mock_get.assert_called_once_with('http://ifconfig.co:8080/json')

    def test_host_match_is_case_insensitive(self):
        result, mock_get = self._run({'url': 'http://IFCONFIG.CO/json'}, 'ifconfig.co')
        self.assertEqual(result, '200 OK\n\nBODY')
        mock_get.assert_called_once()

    def test_multiple_hosts_with_whitespace_are_parsed(self):
        result, mock_get = self._run({'url': 'http://example.com/'},
                                     ' ifconfig.co , example.com ')
        self.assertEqual(result, '200 OK\n\nBODY')
        mock_get.assert_called_once_with('http://example.com/')

    # ---- disallowed / unconfigured requests are rejected and never fetched ----

    def test_disallowed_host_is_rejected(self):
        result, mock_get = self._run({'url': 'http://example.com/'}, 'ifconfig.co')
        body, status = result
        self.assertEqual(status, 403)
        self.assertIn('not in the ALLOWED_HOSTS', body)
        self.assertFalse(mock_get.called)

    def test_userinfo_host_confusion_is_rejected(self):
        # urlparse('http://ifconfig.co@evil.com/').hostname == 'evil.com', so the
        # real target host (evil.com) must be the thing that is checked, not the userinfo
        result, mock_get = self._run({'url': 'http://ifconfig.co@evil.com/'}, 'ifconfig.co')
        body, status = result
        self.assertEqual(status, 403)
        self.assertIn('evil.com', body)
        self.assertFalse(mock_get.called)

    def test_empty_allowlist_fails_closed(self):
        result, mock_get = self._run({'url': 'http://ifconfig.co/json'}, '')
        body, status = result
        self.assertEqual(status, 403)
        self.assertIn('no allowed hosts', body)
        self.assertFalse(mock_get.called)

    def test_unset_allowlist_fails_closed(self):
        result, mock_get = self._run({'url': 'http://ifconfig.co/json'})  # ALLOWED_HOSTS unset
        body, status = result
        self.assertEqual(status, 403)
        self.assertIn('no allowed hosts', body)
        self.assertFalse(mock_get.called)

    # ---- malformed requests are rejected with 400 ----

    def test_missing_url_field_is_rejected(self):
        result, mock_get = self._run({}, 'ifconfig.co')
        body, status = result
        self.assertEqual(status, 400)
        self.assertIn("missing 'url'", body)
        self.assertFalse(mock_get.called)

    def test_invalid_json_is_rejected(self):
        result, mock_get = self._run('not json', 'ifconfig.co')
        body, status = result
        self.assertEqual(status, 400)
        self.assertIn('invalid JSON', body)
        self.assertFalse(mock_get.called)

    # ---- allow list parsing ----

    def test_get_allowed_hosts_parsing(self):
        with mock.patch.dict(os.environ, {'ALLOWED_HOSTS': 'A.com, b.COM ,, '}, clear=False):
            self.assertEqual(main.get_allowed_hosts(), {'a.com', 'b.com'})

    def test_get_allowed_hosts_empty_when_unset(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(main.get_allowed_hosts(), set())


if __name__ == '__main__':
    unittest.main()
