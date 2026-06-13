#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Offline unit tests for the *_show_tags.py registry tag query tools.
#
#  These tests never contact a real registry or the network:
#    * the `harisekhon` framework (normally provided by the `pylib` git submodule,
#      which is not checked out here) is replaced with a minimal in-process fake, and
#    * requests.get is mocked to return canned, optionally paginated, responses.
#
#  Run directly:   python3 tests/test_show_tags.py -v
#  Or via pytest:  pytest tests/test_show_tags.py

from __future__ import absolute_import
from __future__ import print_function

import contextlib
import io
import json
import os
import sys
import types
import unittest
from unittest import mock

srcdir = os.path.abspath(os.path.dirname(__file__))
ROOT = os.path.dirname(srcdir)
sys.path.insert(0, ROOT)

# ---------------------------------------------------------------------------
# Mimic the py2/py3 urllib compatibility shim the real harisekhon lib applies,
# so the tools' `urllib.quote_plus` calls work on Python 3.
# ---------------------------------------------------------------------------
import urllib  # noqa: E402
if not hasattr(urllib, 'quote_plus'):
    import urllib.parse as _urlparse
    urllib.quote_plus = _urlparse.quote_plus


# ---------------------------------------------------------------------------
# Minimal fake `harisekhon` framework, registered in sys.modules BEFORE the
# tools are imported. Only what the tools actually use is implemented.
# ---------------------------------------------------------------------------
class _UnknownError(Exception):
    pass


class _Die(SystemExit):
    pass


def _die(msg):
    raise _Die(str(msg))


def _is_json(content):
    try:
        json.loads(content)
        return True
    except (ValueError, TypeError):
        return False


def _jsonpp(content):
    if not isinstance(content, (str, bytes, bytearray)):
        content = json.dumps(content)
    return json.dumps(json.loads(content), indent=4, sort_keys=True)


class _Log(object):
    def debug(self, *args, **kwargs):
        pass

    def info(self, *args, **kwargs):
        pass

    def warn(self, *args, **kwargs):
        pass

    warning = warn

    def error(self, *args, **kwargs):
        pass

    def isEnabledFor(self, *args, **kwargs):  # noqa: N802 (match logging API)
        return False


class _CLI(object):
    def __init__(self):
        # name-mangled attribute the tools set: self._CLI__parser.usage = ...
        self._CLI__parser = types.SimpleNamespace()
        self.args = []
        self.timeout_default = None
        self._opts = {}
        self._added_opts = []

    def add_opt(self, *args, **kwargs):
        self._added_opts.append(args)

    def get_opt(self, name):
        return self._opts.get(name)

    def add_hostoption(self, *args, **kwargs):
        pass

    def add_useroption(self, *args, **kwargs):
        pass

    def add_ssl_option(self, *args, **kwargs):
        pass

    def usage(self, msg=''):
        raise _Die('usage: {0}'.format(msg))

    def main(self):  # not exercised by these tests
        raise NotImplementedError


_harisekhon = types.ModuleType('harisekhon')
_harisekhon.CLI = _CLI

_utils = types.ModuleType('harisekhon.utils')
_utils.log = _Log()
_utils.die = _die
_utils.prog = 'test'
_utils.isJson = _is_json
_utils.jsonpp = _jsonpp
_utils.support_msg_api = lambda: ''
_utils.UnknownError = _UnknownError
_utils.log_option = lambda *a, **k: None
_utils.validate_host = lambda *a, **k: True
_utils.validate_port = lambda *a, **k: True
_utils.validate_user = lambda *a, **k: True
_utils.validate_password = lambda *a, **k: True
_harisekhon.utils = _utils

sys.modules['harisekhon'] = _harisekhon
sys.modules['harisekhon.utils'] = _utils

# Import the tools under test (now that fakes are in place).
import dockerhub_show_tags          # noqa: E402
import docker_registry_show_tags    # noqa: E402
import quay_show_tags               # noqa: E402


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------
class _Resp(object):
    """Stand-in for a requests Response object."""

    def __init__(self, payload, status_code=200, reason='OK'):
        self.status_code = status_code
        self.reason = reason
        self.content = json.dumps(payload)


def _results(names, next_url=None):
    """DockerHub-style page payload (results + optional next page link)."""
    return {'results': [{'name': name} for name in names], 'next': next_url}


def _tags(names):
    """Docker Registry / Quay-style payload."""
    return {'tags': list(names)}


def run_capture(instance):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        instance.run()
    return buf.getvalue()


# ---------------------------------------------------------------------------
class DockerHubTests(unittest.TestCase):
    def setUp(self):
        # prog contains 'dockerhub' => get_tags() must NOT append '/list'
        dockerhub_show_tags.prog = 'dockerhub_show_tags.py'

    def _make(self, **opts):
        tool = dockerhub_show_tags.DockerHubTags()
        base = {'quiet': False, 'json': False}
        base.update(opts)
        tool._opts = base
        return tool

    @mock.patch('requests.get')
    def test_default_human_output_unchanged(self, mock_get):
        mock_get.return_value = _Resp(_results(['1.0', 'latest']))
        tool = self._make()
        tool.args = ['centos']
        out = run_capture(tool)
        # locks the exact pre-existing human-facing format
        self.assertEqual(out, '\nDockerHub\n\nrepo: centos\ntags: latest\n      1.0\n\n')

    @mock.patch('requests.get')
    def test_quiet_output_unchanged(self, mock_get):
        mock_get.return_value = _Resp(_results(['1.0', 'latest']))
        tool = self._make(quiet=True)
        tool.args = ['centos']
        out = run_capture(tool)
        self.assertEqual(out, 'latest\n1.0\n')

    @mock.patch('requests.get')
    def test_json_output_shape(self, mock_get):
        mock_get.return_value = _Resp(_results(['1.0', 'latest']))
        tool = self._make(json=True)
        tool.args = ['centos']
        out = run_capture(tool)
        # no human header/labels leak into JSON mode
        self.assertNotIn('DockerHub', out)
        self.assertNotIn('repo:', out)
        self.assertEqual(json.loads(out), {'library/centos': ['latest', '1.0']})

    @mock.patch('requests.get')
    def test_json_multiple_repos_keyed_and_sorted(self, mock_get):
        mock_get.side_effect = [
            _Resp(_results(['1.0', 'latest'])),
            _Resp(_results(['2.0'])),
        ]
        tool = self._make(json=True)
        tool.args = ['centos', 'harisekhon/centos-java']
        out = run_capture(tool)
        self.assertEqual(
            json.loads(out),
            {
                'library/centos': ['latest', '1.0'],
                'harisekhon/centos-java': ['2.0'],
            },
        )

    @mock.patch('requests.get')
    def test_pagination_merges_pages(self, mock_get):
        next_url = 'https://registry.hub.docker.com/v2/repositories/library/centos/tags?page=2'
        mock_get.side_effect = [
            _Resp(_results(['1.0'], next_url=next_url)),
            _Resp(_results(['latest', '2.0'])),
        ]
        tool = self._make(json=True)
        tool.args = ['centos']
        out = run_capture(tool)
        # both pages merged, sorted, latest first
        self.assertEqual(json.loads(out), {'library/centos': ['latest', '1.0', '2.0']})
        self.assertEqual(mock_get.call_count, 2)
        # second request follows the 'next' link
        self.assertEqual(mock_get.call_args_list[1][0][0], next_url)

    @mock.patch('requests.get')
    def test_latest_sorted_to_front(self, mock_get):
        mock_get.return_value = _Resp(_results(['b', 'latest', 'a']))
        tool = self._make(json=True)
        tool.args = ['centos']
        out = run_capture(tool)
        self.assertEqual(json.loads(out)['library/centos'], ['latest', 'a', 'b'])

    @mock.patch('requests.get')
    def test_dockerhub_url_has_no_list_suffix(self, mock_get):
        mock_get.return_value = _Resp(_results(['latest']))
        tool = self._make(json=True)
        tool.args = ['harisekhon/centos-java']
        run_capture(tool)
        self.assertEqual(
            mock_get.call_args_list[0][0][0],
            'https://registry.hub.docker.com/v2/repositories/harisekhon/centos-java/tags',
        )

    def test_json_option_registered(self):
        tool = dockerhub_show_tags.DockerHubTags()
        tool.add_options()
        flat = [opt for args in tool._added_opts for opt in args]
        self.assertIn('--json', flat)
        self.assertIn('-j', flat)


# ---------------------------------------------------------------------------
class DockerRegistryTests(unittest.TestCase):
    def setUp(self):
        # prog lacks 'dockerhub' => get_tags() appends '/list'
        dockerhub_show_tags.prog = 'docker_registry_show_tags.py'

    def _make(self, **opts):
        tool = docker_registry_show_tags.DockerRegistryTags()
        base = {'host': 'reg', 'port': 5000, 'user': 'u', 'password': 'p',
                'ssl': True, 'quiet': False, 'json': True}
        base.update(opts)
        tool._opts = base
        return tool

    def test_process_options_builds_https_url_base(self):
        tool = self._make()
        tool.process_options()
        self.assertEqual(tool.url_base, 'https://reg:5000/v2')
        self.assertEqual(tool.user, 'u')
        self.assertEqual(tool.password, 'p')

    def test_process_options_http_without_ssl(self):
        tool = self._make(ssl=False)
        tool.process_options()
        self.assertEqual(tool.url_base, 'http://reg:5000/v2')

    @mock.patch('requests.get')
    def test_private_registry_json_with_auth(self, mock_get):
        mock_get.return_value = _Resp(_tags(['2.0', 'latest', '1.0']))
        tool = self._make()
        tool.process_options()
        tool.args = ['myapp']
        out = run_capture(tool)
        self.assertEqual(json.loads(out), {'library/myapp': ['latest', '1.0', '2.0']})
        # queried the private registry over https, with /list suffix and basic auth
        self.assertEqual(
            mock_get.call_args_list[0][0][0],
            'https://reg:5000/v2/library/myapp/tags/list',
        )
        self.assertEqual(mock_get.call_args_list[0][1]['auth'], ('u', 'p'))

    def test_json_option_registered(self):
        tool = docker_registry_show_tags.DockerRegistryTags()
        tool.add_options()
        flat = [opt for args in tool._added_opts for opt in args]
        self.assertIn('--json', flat)


# ---------------------------------------------------------------------------
class QuayTests(unittest.TestCase):
    def setUp(self):
        # prog lacks 'dockerhub' => get_tags() appends '/list'
        dockerhub_show_tags.prog = 'quay_show_tags.py'

    def _make(self, **opts):
        tool = quay_show_tags.QuayTags()
        base = {'quiet': False, 'json': False}
        base.update(opts)
        tool._opts = base
        return tool

    @mock.patch('requests.get')
    def test_quay_prefix_stripped_in_json(self, mock_get):
        mock_get.return_value = _Resp(_tags(['v0.4.6', 'latest', 'v0.4.8']))
        tool = self._make(json=True)
        tool.args = ['quay.io/coreos/etcd']
        out = run_capture(tool)
        self.assertEqual(json.loads(out), {'coreos/etcd': ['latest', 'v0.4.6', 'v0.4.8']})
        self.assertEqual(
            mock_get.call_args_list[0][0][0],
            'http://quay.io/v2/coreos/etcd/tags/list',
        )

    @mock.patch('requests.get')
    def test_quay_prefix_case_insensitive(self, mock_get):
        mock_get.return_value = _Resp(_tags(['latest']))
        tool = self._make(json=True)
        tool.args = ['QUAY.IO/coreos/etcd']
        out = run_capture(tool)
        self.assertEqual(json.loads(out), {'coreos/etcd': ['latest']})

    @mock.patch('requests.get')
    def test_quay_human_header_preserved(self, mock_get):
        mock_get.return_value = _Resp(_tags(['latest']))
        tool = self._make()
        tool.args = ['coreos/etcd']
        out = run_capture(tool)
        self.assertTrue(out.startswith('\nQuay.io '))


if __name__ == '__main__':
    unittest.main(verbosity=2)
