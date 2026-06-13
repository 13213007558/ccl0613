#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Unit tests for check_jenkins_job_exists.py
#
#  These tests stub out the external ``jenkins`` (python-jenkins) module and the
#  ``harisekhon`` pylib so the plugin can be imported and exercised without those
#  dependencies installed, and mock the Jenkins server return values
#  (``get_all_jobs`` / ``job_exists``) to drive the OK / CRITICAL outcomes.

from __future__ import absolute_import
from __future__ import print_function

import json
import logging
import os
import sys
import types
import unittest

try:
    from unittest import mock
except ImportError:  # Python 2 fallback
    import mock


# ---------------------------------------------------------------------------
# Stub out external dependencies BEFORE importing the module under test, so the
# top-level ``import jenkins`` / ``from harisekhon import ...`` succeed without
# the real packages (the pylib submodule is not checked out in CI / dev here).
# ---------------------------------------------------------------------------

class UsageError(Exception):
    """Raised by the stub base class' usage() so tests can assert option errors."""


class _StubRestNagiosPlugin(object):
    """Minimal stand-in for harisekhon.RestNagiosPlugin.

    Records calls to critical() and turns usage() into a catchable exception so
    the plugin's own option handling and run() logic can be tested in isolation.
    """

    def __init__(self, *args, **kwargs):
        self._opts = {}
        self.criticals = 0

    # option plumbing -------------------------------------------------------
    def add_options(self):
        pass

    def process_options(self):
        pass

    def add_opt(self, *args, **kwargs):
        pass

    def get_opt(self, name):
        return self._opts.get(name)

    # nagios status ---------------------------------------------------------
    def critical(self):
        self.criticals += 1

    def usage(self, msg=''):
        raise UsageError(msg)

    def main(self):  # pragma: no cover - not exercised by these tests
        pass


def _install_stub_modules():
    jenkins_stub = types.ModuleType('jenkins')

    class JenkinsException(Exception):
        pass

    class Jenkins(object):  # placeholder; patched per-test
        def __init__(self, *args, **kwargs):
            pass

    jenkins_stub.JenkinsException = JenkinsException
    jenkins_stub.Jenkins = Jenkins
    sys.modules['jenkins'] = jenkins_stub

    utils_stub = types.ModuleType('harisekhon.utils')
    utils_stub.log = logging.getLogger('test_check_jenkins_job_exists')

    class CriticalError(Exception):
        pass

    utils_stub.ERRORS = {
        'OK': 0,
        'WARNING': 1,
        'CRITICAL': 2,
        'UNKNOWN': 3,
        'DEPENDENT': 4,
    }
    utils_stub.CriticalError = CriticalError
    utils_stub.jsonpp = lambda obj: json.dumps(obj, default=str)
    utils_stub.validate_chars = lambda value, name, chars: True

    harisekhon_stub = types.ModuleType('harisekhon')
    harisekhon_stub.RestNagiosPlugin = _StubRestNagiosPlugin
    harisekhon_stub.utils = utils_stub

    sys.modules['harisekhon'] = harisekhon_stub
    sys.modules['harisekhon.utils'] = utils_stub


_install_stub_modules()

# make sure the module under test (sitting next to this file) is importable
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import check_jenkins_job_exists as checker  # noqa: E402  (import after stubs)


def _make_plugin(**attrs):
    """Build a CheckJenkinsJobExists with connection attrs preset for run()."""
    plugin = checker.CheckJenkinsJobExists()
    plugin.protocol = 'http'
    plugin.host = 'localhost'
    plugin.port = 8080
    plugin.user = 'user'
    plugin.password = 'token'
    plugin.timeout = 30
    plugin.list_jobs = False
    plugin.job = None
    plugin.regex = None
    for key, value in attrs.items():
        setattr(plugin, key, value)
    return plugin


def _fake_server(fullnames=None, job_exists=False):
    server = mock.MagicMock()
    server.get_all_jobs.return_value = [{'fullname': fn} for fn in (fullnames or [])]
    server.job_exists.return_value = job_exists
    return server


class TestRegexMatching(unittest.TestCase):

    def test_regex_match_is_ok(self):
        plugin = _make_plugin(regex='release-2026')
        server = _fake_server(['team/service/release-2026', 'team/other/main'])
        with mock.patch.object(checker.jenkins, 'Jenkins', return_value=server):
            plugin.run()
        self.assertIn('exists', plugin.msg)
        self.assertIn('1 matching', plugin.msg)
        self.assertEqual(plugin.criticals, 0)

    def test_regex_match_counts_multiple(self):
        plugin = _make_plugin(regex=r'release-\d+')
        server = _fake_server([
            'team/service/release-2026',
            'team/service/release-2025',
            'team/service/develop',
        ])
        with mock.patch.object(checker.jenkins, 'Jenkins', return_value=server):
            plugin.run()
        self.assertIn('2 matching', plugin.msg)
        self.assertEqual(plugin.criticals, 0)

    def test_regex_no_match_is_critical(self):
        plugin = _make_plugin(regex='nonexistent-service')
        server = _fake_server(['team/service/release-2026', 'team/other/main'])
        with mock.patch.object(checker.jenkins, 'Jenkins', return_value=server):
            plugin.run()
        self.assertEqual(plugin.criticals, 1)
        self.assertIn('does not exist!', plugin.msg)

    def test_regex_no_jobs_at_all_is_critical(self):
        plugin = _make_plugin(regex='anything')
        server = _fake_server([])
        with mock.patch.object(checker.jenkins, 'Jenkins', return_value=server):
            plugin.run()
        self.assertEqual(plugin.criticals, 1)
        self.assertIn('does not exist!', plugin.msg)


class TestExactJobUnchanged(unittest.TestCase):

    def test_exact_job_exists(self):
        plugin = _make_plugin(job='myjob')
        server = _fake_server(job_exists=True)
        with mock.patch.object(checker.jenkins, 'Jenkins', return_value=server):
            plugin.run()
        self.assertIn('exists', plugin.msg)
        self.assertEqual(plugin.criticals, 0)
        server.job_exists.assert_called_once_with('myjob')
        # exact mode must not enumerate every job
        server.get_all_jobs.assert_not_called()

    def test_exact_job_missing_is_critical(self):
        plugin = _make_plugin(job='myjob')
        server = _fake_server(job_exists=False)
        with mock.patch.object(checker.jenkins, 'Jenkins', return_value=server):
            plugin.run()
        self.assertEqual(plugin.criticals, 1)
        self.assertIn('does not exist!', plugin.msg)


class TestListUnchanged(unittest.TestCase):

    def test_list_jobs_exits_unknown(self):
        plugin = _make_plugin(list_jobs=True)
        server = _fake_server(['team/service/release-2026', 'team/other/main'])
        with mock.patch.object(checker.jenkins, 'Jenkins', return_value=server):
            with self.assertRaises(SystemExit) as ctx:
                plugin.run()
        self.assertEqual(ctx.exception.code, checker.ERRORS['UNKNOWN'])
        server.get_all_jobs.assert_called_once_with()


class TestProcessOptions(unittest.TestCase):

    def _plugin_with_opts(self, **opts):
        plugin = checker.CheckJenkinsJobExists()
        plugin._opts = opts
        return plugin

    def test_job_and_regex_mutually_exclusive(self):
        plugin = self._plugin_with_opts(job='a', regex='b', list=False)
        with self.assertRaises(UsageError):
            plugin.process_options()

    def test_requires_job_or_regex(self):
        plugin = self._plugin_with_opts(job=None, regex=None, list=False)
        with self.assertRaises(UsageError):
            plugin.process_options()

    def test_invalid_regex_raises_usage(self):
        plugin = self._plugin_with_opts(job=None, regex='[', list=False)
        with self.assertRaises(UsageError):
            plugin.process_options()

    def test_valid_regex_sets_msg(self):
        plugin = self._plugin_with_opts(job=None, regex='release-.*', list=False)
        plugin.process_options()
        self.assertEqual(plugin.regex, 'release-.*')
        self.assertIn("matching regex 'release-.*'", plugin.msg)

    def test_exact_job_sets_msg(self):
        plugin = self._plugin_with_opts(job='myjob', regex=None, list=False)
        plugin.process_options()
        self.assertIn("'myjob'", plugin.msg)

    def test_list_mode_skips_job_validation(self):
        plugin = self._plugin_with_opts(job=None, regex=None, list=True)
        # should not raise even though neither --job nor --regex is supplied
        plugin.process_options()
        self.assertTrue(plugin.list_jobs)


if __name__ == '__main__':
    unittest.main()
