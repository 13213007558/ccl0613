#!/usr/bin/env python3
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#
#  https://github.com/HariSekhon/Nagios-Plugins
#
#  License: see accompanying Hari Sekhon LICENSE file
#

"""

Unit tests for the response parsing logic in check_kubernetes_health.py

These tests cover both the default /healthz/ping behaviour and the new
--readyz (/readyz?verbose) parsing, for success and failure responses.

They target the pure parsing helpers directly so they run fast and
deterministically without Docker, a live Kubernetes cluster, or the pylib
submodule being checked out.

"""

from __future__ import absolute_import
from __future__ import unicode_literals

import os
import sys
import types
import unittest

# Make the plugin importable without needing the pylib submodule or a live
# cluster:
#   1) add the repo root (the parent of this tests/ dir) to sys.path
#   2) if the real 'harisekhon' library isn't available, install a minimal
#      stub so the plugin's top-level 'from harisekhon import RestNagiosPlugin'
#      succeeds instead of calling sys.exit(4). The parsing helpers under test
#      don't depend on the base class.
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_TESTS_DIR)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

try:  # pragma: no cover - exercised implicitly depending on environment
    import harisekhon  # noqa: F401
except ImportError:  # pragma: no cover
    _fake = types.ModuleType('harisekhon')

    class _RestNagiosPlugin(object):  # minimal stand-in base class
        def __init__(self, *args, **kwargs):
            pass

    _fake.RestNagiosPlugin = _RestNagiosPlugin
    sys.modules['harisekhon'] = _fake

# pylint: disable=wrong-import-position
from check_kubernetes_health import parse_healthz_content, parse_readyz_content


class TestHealthzParsing(unittest.TestCase):
    """Default /healthz/ping behaviour must remain unchanged."""

    def test_healthz_ok(self):
        status, msg = parse_healthz_content('ok')
        self.assertEqual(status, 'OK')
        self.assertEqual(msg, "Kubernetes health = 'ok'")

    def test_healthz_not_ok_is_critical(self):
        status, msg = parse_healthz_content('unhealthy')
        self.assertEqual(status, 'CRITICAL')
        self.assertEqual(msg, "Kubernetes health = 'unhealthy'")

    def test_healthz_empty_is_critical(self):
        # the original logic treats anything that isn't exactly 'ok' as CRITICAL
        status, _ = parse_healthz_content('')
        self.assertEqual(status, 'CRITICAL')


class TestReadyzParsingSuccess(unittest.TestCase):

    def test_readyz_plain_ok(self):
        # non-verbose /readyz simply returns 'ok'
        status, msg = parse_readyz_content('ok')
        self.assertEqual(status, 'OK')
        self.assertEqual(msg, "Kubernetes readyz = 'ok'")

    def test_readyz_verbose_all_passed(self):
        body = '\n'.join([
            '[+]ping ok',
            '[+]log ok',
            '[+]etcd ok',
            '[+]informer-sync ok',
            'readyz check passed',
        ]) + '\n'
        status, msg = parse_readyz_content(body)
        self.assertEqual(status, 'OK')
        # the trailing 'readyz check passed' summary line must not be counted
        self.assertIn('4/4 checks ok', msg)
        self.assertIn('passed', msg)

    def test_readyz_verbose_passed_without_summary_line(self):
        body = '\n'.join([
            '[+]ping ok',
            '[+]etcd ok',
        ])
        status, msg = parse_readyz_content(body)
        self.assertEqual(status, 'OK')
        self.assertIn('2/2 checks ok', msg)


class TestReadyzParsingFailure(unittest.TestCase):

    def test_readyz_single_failure(self):
        body = '\n'.join([
            '[+]ping ok',
            '[-]etcd failed: reason withheld',
            '[+]log ok',
            'readyz check failed',
        ])
        status, msg = parse_readyz_content(body)
        self.assertEqual(status, 'CRITICAL')
        self.assertIn('1/3 checks failed', msg)
        self.assertIn('etcd', msg)

    def test_readyz_multiple_failures_lists_all_names(self):
        body = '\n'.join([
            '[+]ping ok',
            '[-]etcd failed: reason withheld',
            '[+]log ok',
            '[-]poststarthook/start-cluster-authentication-info-controller failed',
            'readyz check failed',
        ])
        status, msg = parse_readyz_content(body)
        self.assertEqual(status, 'CRITICAL')
        self.assertIn('2/4 checks failed', msg)
        self.assertIn('etcd', msg)
        # full component name (including the slash) should be preserved
        self.assertIn('poststarthook/start-cluster-authentication-info-controller', msg)

    def test_readyz_empty_is_unknown(self):
        status, msg = parse_readyz_content('')
        self.assertEqual(status, 'UNKNOWN')
        self.assertIn('empty', msg)

    def test_readyz_whitespace_only_is_unknown(self):
        status, _ = parse_readyz_content('   \n  \n')
        self.assertEqual(status, 'UNKNOWN')

    def test_readyz_none_is_unknown(self):
        status, _ = parse_readyz_content(None)
        self.assertEqual(status, 'UNKNOWN')

    def test_readyz_unrecognised_body_is_critical(self):
        # e.g. an HTTP error page body with no [+]/[-] check lines
        status, msg = parse_readyz_content('Internal Server Error')
        self.assertEqual(status, 'CRITICAL')
        self.assertIn('not ready', msg)
        self.assertIn('Internal Server Error', msg)


if __name__ == '__main__':
    unittest.main()
