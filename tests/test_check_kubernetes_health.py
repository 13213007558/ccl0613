#!/usr/bin/env python3
# coding=utf-8

"""Tests for check_kubernetes_health.py – covers /healthz/ping (liveness)
and /readyz (readiness) endpoints with both success and failure responses.

Run:  python3 tests/test_check_kubernetes_health.py
  or: python3 -m pytest tests/test_check_kubernetes_health.py -v
"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import os
import sys
import types
import unittest
from unittest.mock import MagicMock

# ---------------------------------------------------------------------------
# Inject a minimal harisekhon stub so the module can be imported without the
# real harisekhon library installed.
# ---------------------------------------------------------------------------
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))


class _RestNagiosPluginStub:
    """Minimal stand-in for harisekhon.RestNagiosPlugin."""

    def __init__(self):
        self.name = None
        self.default_port = 80
        self.path = None
        self.auth = True
        self.json = False
        self.msg = ''
        self.status = 'OK'
        self.headers = {}

    # status escalation mirrors the real NagiosPlugin
    def ok(self):
        self.status = 'OK'

    def warning(self):
        if self.status != 'CRITICAL':
            self.status = 'WARNING'

    def critical(self):
        self.status = 'CRITICAL'

    def unknown(self):
        if self.status == 'OK':
            self.status = 'UNKNOWN'

    def add_opt(self, *args, **kwargs):
        pass

    def get_opt(self, name):
        return None

    def no_args(self):
        pass


# Make `from harisekhon import RestNagiosPlugin` succeed inside the module.
_harisekhon_mock = types.ModuleType('harisekhon')
_harisekhon_mock.RestNagiosPlugin = _RestNagiosPluginStub
sys.modules['harisekhon'] = _harisekhon_mock

# Ensure repo root is on sys.path so `import check_kubernetes_health` works.
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import check_kubernetes_health  # noqa: E402

CheckKubernetesHealth = check_kubernetes_health.CheckKubernetesHealth


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_req(content, status_code=200):
    """Build a mock requests.Response with *content* (str or bytes)."""
    req = MagicMock()
    req.content = content
    req.status_code = status_code
    return req


# ===================================================================
# Liveness tests – /healthz/ping (default, backwards-compatible)
# ===================================================================

class TestLivenessPing(unittest.TestCase):
    """Default /healthz/ping behaviour – must stay backwards-compatible."""

    def setUp(self):
        self.check = CheckKubernetesHealth()
        # path defaults to /healthz/ping in __init__
        self.assertFalse(self.check.is_readyz)

    # -- success ----------------------------------------------------------

    def test_liveness_ok(self):
        self.check.parse(_make_req('ok'))
        self.assertEqual(self.check.status, 'OK')
        self.assertIn('ok', self.check.msg)

    # -- failure ----------------------------------------------------------

    def test_liveness_not_ok(self):
        self.check.parse(_make_req('error: something bad'))
        self.assertEqual(self.check.status, 'CRITICAL')

    def test_liveness_empty_body(self):
        self.check.parse(_make_req(''))
        self.assertEqual(self.check.status, 'CRITICAL')

    def test_liveness_ok_with_trailing_whitespace(self):
        # "ok\n" is NOT exactly "ok" → should be critical (existing behaviour)
        self.check.parse(_make_req('ok\n'))
        self.assertEqual(self.check.status, 'CRITICAL')

    # -- bytes handling ---------------------------------------------------

    def test_liveness_ok_bytes(self):
        self.check.parse(_make_req(b'ok'))
        self.assertEqual(self.check.status, 'OK')
        self.assertIn('ok', self.check.msg)


# ===================================================================
# Readiness tests – /readyz
# ===================================================================

class TestReadyzOverall(unittest.TestCase):
    """Simple /readyz responses (no individual component lines)."""

    def setUp(self):
        self.check = CheckKubernetesHealth()
        self.check.path = '/readyz'
        self.assertTrue(self.check.is_readyz)

    # -- success ----------------------------------------------------------

    def test_readyz_plain_ok(self):
        self.check.parse(_make_req('ok'))
        self.assertEqual(self.check.status, 'OK')
        self.assertIn('ok', self.check.msg)

    def test_readyz_ok_bytes(self):
        self.check.parse(_make_req(b'ok'))
        self.assertEqual(self.check.status, 'OK')

    # -- failure ----------------------------------------------------------

    def test_readyz_plain_failure(self):
        self.check.parse(_make_req('readyz check failed'))
        self.assertEqual(self.check.status, 'CRITICAL')
        self.assertIn('readiness', self.check.msg)

    def test_readyz_empty_body(self):
        self.check.parse(_make_req(''))
        self.assertEqual(self.check.status, 'CRITICAL')


class TestReadyzMultilineSuccess(unittest.TestCase):
    """/readyz with detailed per-component output – all passing."""

    READYZ_ALL_OK = """\
[+]ping ok
[+]log ok
[+]etcd ok
[+]informer-sync ok
ok
"""

    def setUp(self):
        self.check = CheckKubernetesHealth()
        self.check.path = '/readyz'

    def test_all_components_pass(self):
        self.check.parse(_make_req(self.READYZ_ALL_OK))
        self.assertEqual(self.check.status, 'OK')
        self.assertIn('4 check(s) passed', self.check.msg)

    def test_message_says_readiness(self):
        self.check.parse(_make_req(self.READYZ_ALL_OK))
        self.assertIn('readiness', self.check.msg)

    def test_bytes_multiline(self):
        self.check.parse(_make_req(self.READYZ_ALL_OK.encode('utf-8')))
        self.assertEqual(self.check.status, 'OK')


class TestReadyzMultilineFailure(unittest.TestCase):
    """/readyz with one or more failing component checks."""

    READYZ_ONE_FAIL = """\
[+]ping ok
[+]log ok
[-]etcd failed: reason withheld
[+]informer-sync ok
readyz check failed
"""

    READYZ_MULTI_FAIL = """\
[+]ping ok
[-]etcd failed: connection refused
[-]apiserver-live-endpoint failed: not ready
readyz check failed
"""

    def setUp(self):
        self.check = CheckKubernetesHealth()
        self.check.path = '/readyz'

    def test_single_component_failure(self):
        self.check.parse(_make_req(self.READYZ_ONE_FAIL))
        self.assertEqual(self.check.status, 'CRITICAL')
        self.assertIn('[-]etcd failed', self.check.msg)
        # passing checks should also be mentioned
        self.assertIn('passing', self.check.msg)

    def test_multiple_component_failures(self):
        self.check.parse(_make_req(self.READYZ_MULTI_FAIL))
        self.assertEqual(self.check.status, 'CRITICAL')
        self.assertIn('[-]etcd failed', self.check.msg)
        self.assertIn('[-]apiserver-live-endpoint failed', self.check.msg)

    def test_nagios_output_semicolon_separated(self):
        """Multiple failures are joined with '; ' for readability in Nagios."""
        self.check.parse(_make_req(self.READYZ_MULTI_FAIL))
        self.assertIn('; ', self.check.msg)

    def test_no_false_passing_when_all_fail(self):
        body = "[-]etcd failed: down\nreadyz check failed\n"
        self.check.parse(_make_req(body))
        self.assertEqual(self.check.status, 'CRITICAL')
        self.assertNotIn('passing', self.check.msg)

    def test_component_failure_bytes(self):
        self.check.parse(_make_req(self.READYZ_ONE_FAIL.encode('utf-8')))
        self.assertEqual(self.check.status, 'CRITICAL')
        self.assertIn('[-]etcd failed', self.check.msg)


class TestReadyzEdgeCases(unittest.TestCase):
    """Edge cases: blank lines, extra whitespace, unusual content."""

    def setUp(self):
        self.check = CheckKubernetesHealth()
        self.check.path = '/readyz'

    def test_blank_lines_ignored(self):
        body = "\n\n[+]ping ok\n\nok\n\n"
        self.check.parse(_make_req(body))
        self.assertEqual(self.check.status, 'OK')

    def test_lines_with_leading_whitespace(self):
        body = "  [+]ping ok  \n  ok  \n"
        self.check.parse(_make_req(body))
        self.assertEqual(self.check.status, 'OK')

    def test_only_failure_lines_no_overall_indicator(self):
        """No bare 'ok' line and a failing component → CRITICAL."""
        body = "[-]etcd failed: timeout\n"
        self.check.parse(_make_req(body))
        self.assertEqual(self.check.status, 'CRITICAL')

    def test_no_components_no_ok_line(self):
        """Arbitrary text with no component markers and no 'ok' → CRITICAL."""
        body = "something unexpected\n"
        self.check.parse(_make_req(body))
        self.assertEqual(self.check.status, 'CRITICAL')
        self.assertIn('readiness', self.check.msg)


# ===================================================================
# Option / wiring tests
# ===================================================================

class TestDefaultsAndOptions(unittest.TestCase):
    """Verify default configuration and option handling."""

    def test_default_path_is_healthz_ping(self):
        check = CheckKubernetesHealth()
        self.assertEqual(check.path, '/healthz/ping')
        self.assertFalse(check.is_readyz)

    def test_default_port_is_8001(self):
        check = CheckKubernetesHealth()
        self.assertEqual(check.default_port, 8001)

    def test_auth_is_optional(self):
        check = CheckKubernetesHealth()
        self.assertEqual(check.auth, 'optional')

    def test_json_disabled(self):
        check = CheckKubernetesHealth()
        self.assertFalse(check.json)

    def test_version_bumped(self):
        self.assertNotEqual(check_kubernetes_health.__version__, '0.2.1')


if __name__ == '__main__':
    unittest.main()
