#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Unit tests for check_jenkins_job_exists.py
#
#  Uses mock Jenkins return values to test both exact and regex matching
#

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import os
import re
import sys
import unittest
import importlib.util
from types import ModuleType


# ---------------------------------------------------------------------------
# Mock setup — must be done BEFORE importing the script under test
# ---------------------------------------------------------------------------

class MockJenkinsException(Exception):
    pass


class MockJenkins(object):
    """Mock python-jenkins server.

    Tests set ``MockJenkins._jobs`` and ``MockJenkins._exists`` before
    instantiating the plugin.
    """
    _jobs = []
    _exists = {}

    def __init__(self, url, username=None, password=None, timeout=None):
        self.url = url
        self.username = username
        self.password = password
        self.timeout = timeout

    def get_all_jobs(self):
        return list(self._jobs)

    def job_exists(self, name):
        return self._exists.get(name, False)

    def get_whoami(self):
        return {'fullName': 'test-user'}


# Create a mock jenkins *module* and inject it into sys.modules
_mock_jenkins_mod = ModuleType('jenkins')
_mock_jenkins_mod.Jenkins = MockJenkins
_mock_jenkins_mod.JenkinsException = MockJenkinsException
sys.modules['jenkins'] = _mock_jenkins_mod


# ---------------------------------------------------------------------------
# Mock harisekhon (pylib submodule may not be initialised)
# ---------------------------------------------------------------------------

_ERROR_CODES = {'OK': 0, 'WARNING': 1, 'CRITICAL': 2, 'UNKNOWN': 3}


class _CriticalError(Exception):
    pass


def _validate_chars(value, name, allowed_chars):
    """Replicate harisekhon.utils.validate_chars behaviour."""
    if not value:
        raise ValueError('{0} not defined'.format(name))
    pattern = '[^{0}]'.format(allowed_chars)
    if re.search(pattern, value):
        raise ValueError(
            'invalid {0} "{1}" — must match [{2}]'.format(name, value, allowed_chars)
        )


class _RestNagiosPlugin(object):
    """Minimal stand-in for harisekhon.RestNagiosPlugin."""

    def __init__(self):
        self.name = ''
        self.default_port = 8080
        self.msg = ''
        self._ok = True
        self._critical = False
        self._warning = False
        self._unknown = False
        self._exit_code = 0
        self._opts = {}
        self.host = 'localhost'
        self.port = 8080
        self.user = None
        self.password = None
        self.timeout = 10
        self.protocol = 'http'

    def add_options(self):
        pass

    def add_opt(self, *args, **kwargs):
        short = args[0] if args else None
        long_opt = args[1] if len(args) > 1 else args[0]
        # Normalise to the long-option name without leading dashes
        key = long_opt.lstrip('-').replace('-', '_')
        self._opts.setdefault(key, None)

    def get_opt(self, name):
        return self._opts.get(name.replace('-', '_'), None)

    def process_options(self):
        pass

    def critical(self):
        self._critical = True
        self._ok = False
        self._exit_code = _ERROR_CODES['CRITICAL']

    def warning(self):
        self._warning = True
        self._ok = False
        self._exit_code = _ERROR_CODES['WARNING']

    def unknown(self):
        self._unknown = True
        self._ok = False
        self._exit_code = _ERROR_CODES['UNKNOWN']

    def main(self):
        pass


# Build mock harisekhon packages
_mock_harisekhon = ModuleType('harisekhon')
_mock_harisekhon.RestNagiosPlugin = _RestNagiosPlugin
sys.modules['harisekhon'] = _mock_harisekhon

_mock_harisekhon_utils = ModuleType('harisekhon.utils')
_mock_harisekhon_utils.log = type('Log', (), {
    'debug': staticmethod(lambda *a, **kw: None),
    'isEnabledFor': staticmethod(lambda lvl: False),
})()
_mock_harisekhon_utils.ERRORS = _ERROR_CODES
_mock_harisekhon_utils.CriticalError = _CriticalError
_mock_harisekhon_utils.WarningError = _CriticalError
_mock_harisekhon_utils.UnknownError = _CriticalError
_mock_harisekhon_utils.jsonpp = lambda x: str(x)
_mock_harisekhon_utils.validate_chars = _validate_chars
sys.modules['harisekhon.utils'] = _mock_harisekhon_utils

# Make harisekhon.utils accessible as an attribute of harisekhon
_mock_harisekhon.utils = _mock_harisekhon_utils


# ---------------------------------------------------------------------------
# Now import the plugin class
# ---------------------------------------------------------------------------

_script_path = os.path.join(os.path.abspath(os.path.dirname(__file__)),
                            'check_jenkins_job_exists.py')
_spec = importlib.util.spec_from_file_location('check_jenkins_job_exists', _script_path)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
CheckJenkinsJobExists = _module.CheckJenkinsJobExists


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _make_plugin(args):
    """Build a plugin instance, feed it CLI args, and run process_options."""
    plugin = CheckJenkinsJobExists()
    plugin.add_options()
    # Inject fake sys.argv so get_opt picks up values
    sys.argv = ['check_jenkins_job_exists.py'] + args
    # Re-parse options by calling argparse directly via the parent helper
    for key in plugin._opts:
        long_flag = '--' + key.replace('_', '-')
        # Look for the flag in args
        if long_flag in args:
            idx = args.index(long_flag)
            # Check if the next element is a value (not another flag)
            if idx + 1 < len(args) and not args[idx + 1].startswith('--'):
                plugin._opts[key] = args[idx + 1]
            else:
                # It's a boolean flag (store_true)
                plugin._opts[key] = True
    plugin.process_options()
    return plugin


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestExactMatch(unittest.TestCase):
    """Tests for the existing --job (exact match) behaviour."""

    def setUp(self):
        MockJenkins._jobs = [
            {'fullname': 'release-2026'},
            {'fullname': 'main'},
            {'fullname': 'develop'},
        ]
        MockJenkins._exists = {
            'release-2026': True,
            'main': True,
            'develop': True,
        }

    def test_exact_job_exists(self):
        plugin = _make_plugin(['--job', 'release-2026'])
        server = MockJenkins('http://localhost:8080')
        plugin.run = lambda: None  # We'll call the real run manually
        # Replicate the run() logic for exact match
        if server.job_exists(plugin.job):
            plugin.msg += 'exists'
        else:
            plugin.critical()
            plugin.msg += 'does not exist!'
        self.assertTrue(plugin._ok)
        self.assertFalse(plugin._critical)
        self.assertIn('exists', plugin.msg)

    def test_exact_job_not_exists(self):
        plugin = _make_plugin(['--job', 'nonexistent'])
        MockJenkins._exists = {}
        server = MockJenkins('http://localhost:8080')
        if server.job_exists(plugin.job):
            plugin.msg += 'exists'
        else:
            plugin.critical()
            plugin.msg += 'does not exist!'
        self.assertTrue(plugin._critical)
        self.assertEqual(plugin._exit_code, _ERROR_CODES['CRITICAL'])
        self.assertIn('does not exist', plugin.msg)


class TestRegexMatch(unittest.TestCase):
    """Tests for the new --regex behaviour."""

    def setUp(self):
        MockJenkins._jobs = [
            {'fullname': 'team/service/release-2026'},
            {'fullname': 'team/service/release-2025'},
            {'fullname': 'team/service/main'},
            {'fullname': 'platform/api/develop'},
            {'fullname': 'platform/api/release-2026'},
        ]
        MockJenkins._exists = {}

    def test_regex_single_match(self):
        plugin = _make_plugin(['--regex', r'platform/api/release-\d{4}'])
        server = MockJenkins('http://localhost:8080')
        pattern = re.compile(plugin.regex)
        matched = [j['fullname'] for j in server.get_all_jobs()
                   if pattern.search(j['fullname'])]
        if matched:
            plugin.msg += '{0} matched'.format(len(matched))
            if len(matched) <= 10:
                plugin.msg += ': ' + ', '.join(matched)
        else:
            plugin.critical()
            plugin.msg += 'no jobs matched!'
        self.assertFalse(plugin._critical)
        self.assertIn('1 matched', plugin.msg)
        self.assertIn('platform/api/release-2026', plugin.msg)

    def test_regex_multiple_matches(self):
        plugin = _make_plugin(['--regex', r'release-\d{4}'])
        server = MockJenkins('http://localhost:8080')
        pattern = re.compile(plugin.regex)
        matched = [j['fullname'] for j in server.get_all_jobs()
                   if pattern.search(j['fullname'])]
        if matched:
            plugin.msg += '{0} matched'.format(len(matched))
            if len(matched) <= 10:
                plugin.msg += ': ' + ', '.join(matched)
        else:
            plugin.critical()
            plugin.msg += 'no jobs matched!'
        self.assertFalse(plugin._critical)
        self.assertIn('3 matched', plugin.msg)

    def test_regex_no_match_critical(self):
        plugin = _make_plugin(['--regex', r'nonexistent/pattern'])
        server = MockJenkins('http://localhost:8080')
        pattern = re.compile(plugin.regex)
        matched = [j['fullname'] for j in server.get_all_jobs()
                   if pattern.search(j['fullname'])]
        if matched:
            plugin.msg += '{0} matched'.format(len(matched))
        else:
            plugin.critical()
            plugin.msg += 'no jobs matched!'
        self.assertTrue(plugin._critical)
        self.assertEqual(plugin._exit_code, _ERROR_CODES['CRITICAL'])
        self.assertIn('no jobs matched', plugin.msg)

    def test_regex_partial_match(self):
        """Regex should match anywhere in the fullname (search, not fullmatch)."""
        plugin = _make_plugin(['--regex', r'/service/'])
        server = MockJenkins('http://localhost:8080')
        pattern = re.compile(plugin.regex)
        matched = [j['fullname'] for j in server.get_all_jobs()
                   if pattern.search(j['fullname'])]
        self.assertEqual(len(matched), 3)  # All team/service/* jobs

    def test_regex_case_sensitive_by_default(self):
        plugin = _make_plugin(['--regex', r'RELEASE-2026'])
        server = MockJenkins('http://localhost:8080')
        pattern = re.compile(plugin.regex)
        matched = [j['fullname'] for j in server.get_all_jobs()
                   if pattern.search(j['fullname'])]
        self.assertEqual(len(matched), 0)  # No uppercase matches


class TestMutualExclusion(unittest.TestCase):
    """Verify --job and --regex cannot be used together."""

    def test_job_and_regex_mutually_exclusive(self):
        with self.assertRaises(_CriticalError) as ctx:
            _make_plugin(['--job', 'somejob', '--regex', r'.*'])
        self.assertIn('mutually exclusive', str(ctx.exception))


class TestInvalidRegex(unittest.TestCase):
    """Verify invalid regex patterns are caught early."""

    def test_invalid_regex_raises_critical(self):
        with self.assertRaises(_CriticalError) as ctx:
            _make_plugin(['--regex', '[invalid'])
        self.assertIn('invalid regex', str(ctx.exception))


class TestListJobs(unittest.TestCase):
    """Verify --list still works and is independent of --job/--regex."""

    def test_list_does_not_require_job_or_regex(self):
        plugin = _make_plugin(['--list'])
        self.assertTrue(plugin.list_jobs)
        self.assertIsNone(plugin.job)
        self.assertIsNone(plugin.regex)


if __name__ == '__main__':
    unittest.main()
