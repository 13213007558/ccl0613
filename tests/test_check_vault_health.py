#!/usr/bin/env python3
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Unit tests for check_vault_health.parse_json()
#
#  Covers:
#    - replication DR / performance mode present, absent, or null
#    - --expected-dr-mode / --expected-performance-mode match and mismatch
#    - existing behaviour: initialised, standby, sealed, time skew
#
#  The harisekhon pylib submodule is not required: a lightweight stub is
#  injected into sys.modules before check_vault_health is imported.
#

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import sys
import time
import types
import unittest
from unittest.mock import MagicMock

# ---------------------------------------------------------------------------
# Stub out the harisekhon package so the plugin can be imported without the
# real pylib submodule being checked out.
# ---------------------------------------------------------------------------

_REPL_MODULES = {}
_orig_path = list(sys.path)
_orig_modules = dict(sys.modules)

for _name in ('harisekhon', 'harisekhon.utils', 'harisekhon.nagiosplugin'):
    if _name not in sys.modules:
        _REPL_MODULES[_name] = types.ModuleType(_name)
        sys.modules[_name] = _REPL_MODULES[_name]


class _StubPlugin:
    """Minimal stand-in for harisekhon.RestNagiosPlugin.

    Provides just enough surface area for CheckVaultHealth.parse_json() and
    the option/threshold helpers it calls.
    """

    def __init__(self):
        self.msg = ''
        self._critical = False
        self._warning = False
        self._opts = {}

    # Nagios severity helpers (accumulate – never downgrade)
    def critical(self):
        self._critical = True

    def warning(self):
        if not self._critical:
            self._warning = True

    # Option plumbing
    def add_opt(self, *args, **kwargs):
        pass

    def get_opt(self, name):
        return self._opts.get(name)

    # Threshold plumbing
    def add_thresholds(self, *args, **kwargs):
        pass

    def validate_thresholds(self, **kwargs):
        pass

    def check_thresholds(self, value):
        pass

    def get_perf_thresholds(self):
        return ''

    def usage(self, msg):
        raise SystemExit(msg)


# Expose RestNagiosPlugin where check_vault_health.py expects it.
sys.modules['harisekhon'].RestNagiosPlugin = _StubPlugin

# Make sure the repo root is on sys.path so `import check_vault_health` works.
_SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import check_vault_health as cvh  # noqa: E402  (must follow stub setup)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _base_opts():
    """Default option dict matching a bare invocation of the plugin."""
    return {
        'standby': False,
        'sealed': False,
        'unsealed': False,
        'expected_dr_mode': None,
        'expected_performance_mode': None,
    }


def _make_checker(opts=None):
    """Return a CheckVaultHealth instance with opts pre-loaded."""
    checker = cvh.CheckVaultHealth.__new__(cvh.CheckVaultHealth)
    _StubPlugin.__init__(checker)
    checker._opts = dict(_base_opts())
    if opts:
        checker._opts.update(opts)
    return checker


def _health_payload(**overrides):
    """Return a realistic /v1/sys/health JSON body."""
    payload = {
        'initialized': True,
        'cluster_name': 'vault-cluster-test',
        'sealed': False,
        'standby': False,
        'server_time_utc': int(time.time()),
        'replication_dr_mode': 'disabled',
        'replication_performance_mode': 'disabled',
    }
    payload.update(overrides)
    return payload


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestReplicationModeParsing(unittest.TestCase):
    """parse_json() must surface replication modes and survive their absence."""

    def test_dr_and_perf_modes_present(self):
        checker = _make_checker()
        checker.parse_json(_health_payload(
            replication_dr_mode='primary',
            replication_performance_mode='secondary',
        ))
        self.assertIn('DR replication mode = primary', checker.msg)
        self.assertIn('performance replication mode = secondary', checker.msg)

    def test_modes_absent_no_crash(self):
        """Older Vault (< 0.8) omits replication keys entirely."""
        payload = _health_payload()
        del payload['replication_dr_mode']
        del payload['replication_performance_mode']

        checker = _make_checker()
        checker.parse_json(payload)

        self.assertIn('DR replication mode = N/A', checker.msg)
        self.assertIn('performance replication mode = N/A', checker.msg)
        self.assertFalse(checker._critical)
        self.assertFalse(checker._warning)

    def test_modes_null_shown_as_na(self):
        """Some Vault builds return the keys with a JSON null value."""
        checker = _make_checker()
        checker.parse_json(_health_payload(
            replication_dr_mode=None,
            replication_performance_mode=None,
        ))
        self.assertIn('DR replication mode = N/A', checker.msg)
        self.assertIn('performance replication mode = N/A', checker.msg)
        self.assertFalse(checker._critical)

    def test_only_dr_present(self):
        payload = _health_payload()
        del payload['replication_performance_mode']

        checker = _make_checker()
        checker.parse_json(payload)

        self.assertIn('DR replication mode = disabled', checker.msg)
        self.assertIn('performance replication mode = N/A', checker.msg)


class TestExpectedReplicationMode(unittest.TestCase):
    """--expected-dr-mode / --expected-performance-mode must trigger critical on mismatch."""

    # ---- DR mode ---------------------------------------------------------

    def test_expected_dr_mode_match(self):
        checker = _make_checker({'expected_dr_mode': 'primary'})
        checker.parse_json(_health_payload(replication_dr_mode='primary'))
        self.assertFalse(checker._critical)

    def test_expected_dr_mode_mismatch(self):
        checker = _make_checker({'expected_dr_mode': 'primary'})
        checker.parse_json(_health_payload(replication_dr_mode='disabled'))
        self.assertTrue(checker._critical)
        self.assertIn('expected primary', checker.msg)

    def test_expected_dr_mode_field_absent(self):
        payload = _health_payload()
        del payload['replication_dr_mode']

        checker = _make_checker({'expected_dr_mode': 'disabled'})
        checker.parse_json(payload)

        self.assertTrue(checker._critical)
        self.assertIn('field not reported by server', checker.msg)

    def test_expected_dr_mode_field_null(self):
        checker = _make_checker({'expected_dr_mode': 'disabled'})
        checker.parse_json(_health_payload(replication_dr_mode=None))
        self.assertTrue(checker._critical)
        self.assertIn('field not reported by server', checker.msg)

    # ---- Performance mode ------------------------------------------------

    def test_expected_perf_mode_match(self):
        checker = _make_checker({'expected_performance_mode': 'secondary'})
        checker.parse_json(_health_payload(replication_performance_mode='secondary'))
        self.assertFalse(checker._critical)

    def test_expected_perf_mode_mismatch(self):
        checker = _make_checker({'expected_performance_mode': 'primary'})
        checker.parse_json(_health_payload(replication_performance_mode='disabled'))
        self.assertTrue(checker._critical)
        self.assertIn('expected primary', checker.msg)

    def test_expected_perf_mode_field_absent(self):
        payload = _health_payload()
        del payload['replication_performance_mode']

        checker = _make_checker({'expected_performance_mode': 'disabled'})
        checker.parse_json(payload)

        self.assertTrue(checker._critical)
        self.assertIn('field not reported by server', checker.msg)

    # ---- Both at once ----------------------------------------------------

    def test_both_expected_both_match(self):
        checker = _make_checker({
            'expected_dr_mode': 'primary',
            'expected_performance_mode': 'secondary',
        })
        checker.parse_json(_health_payload(
            replication_dr_mode='primary',
            replication_performance_mode='secondary',
        ))
        self.assertFalse(checker._critical)

    def test_both_expected_one_mismatch(self):
        checker = _make_checker({
            'expected_dr_mode': 'primary',
            'expected_performance_mode': 'primary',
        })
        checker.parse_json(_health_payload(
            replication_dr_mode='primary',
            replication_performance_mode='disabled',
        ))
        self.assertTrue(checker._critical)


class TestExistingBehaviorPreserved(unittest.TestCase):
    """Ensure standby, sealed and time-skew logic is unchanged."""

    # ---- Initialized -----------------------------------------------------

    def test_initialized(self):
        checker = _make_checker()
        checker.parse_json(_health_payload())
        self.assertIn('initialized', checker.msg)
        self.assertFalse(checker._critical)

    def test_not_initialized_is_critical(self):
        checker = _make_checker()
        checker.parse_json(_health_payload(initialized=False))
        self.assertIn('not initialized', checker.msg)
        self.assertTrue(checker._critical)

    # ---- Standby ---------------------------------------------------------

    def test_standby_not_allowed_is_warning(self):
        checker = _make_checker()  # standby opt = False
        checker.parse_json(_health_payload(standby=True))
        self.assertTrue(checker._warning)
        self.assertIn('standby = True!', checker.msg)

    def test_standby_allowed(self):
        checker = _make_checker({'standby': True})
        checker.parse_json(_health_payload(standby=True))
        self.assertFalse(checker._warning)
        self.assertFalse(checker._critical)
        self.assertIn('standby = True', checker.msg)

    def test_not_standby_no_warning(self):
        checker = _make_checker()
        checker.parse_json(_health_payload(standby=False))
        self.assertFalse(checker._warning)
        self.assertIn('standby = False', checker.msg)

    # ---- Sealed ----------------------------------------------------------

    def test_sealed_when_unsealed_expected_is_critical(self):
        checker = _make_checker({'unsealed': True})
        checker.parse_json(_health_payload(sealed=True))
        self.assertTrue(checker._critical)
        self.assertIn('expected unsealed', checker.msg)

    def test_unsealed_when_sealed_expected_is_critical(self):
        checker = _make_checker({'sealed': True})
        checker.parse_json(_health_payload(sealed=False))
        self.assertTrue(checker._critical)
        self.assertIn('expected sealed', checker.msg)

    def test_sealed_no_expectation_ok(self):
        checker = _make_checker()
        checker.parse_json(_health_payload(sealed=True))
        self.assertFalse(checker._critical)
        self.assertIn('sealed = True', checker.msg)

    def test_unsealed_no_expectation_ok(self):
        checker = _make_checker()
        checker.parse_json(_health_payload(sealed=False))
        self.assertFalse(checker._critical)
        self.assertIn('sealed = False', checker.msg)

    # ---- Time skew -------------------------------------------------------

    def test_time_skew_in_output(self):
        checker = _make_checker()
        checker.parse_json(_health_payload(server_time_utc=int(time.time())))
        self.assertIn('time skew', checker.msg)
        self.assertIn('time_skew=', checker.msg)
        self.assertIn('|', checker.msg)

    def test_large_time_skew_does_not_affect_replication_check(self):
        """Even with a big skew the replication section must still render."""
        checker = _make_checker()
        checker.parse_json(_health_payload(
            server_time_utc=int(time.time()) - 9999,
            replication_dr_mode='primary',
        ))
        self.assertIn('DR replication mode = primary', checker.msg)
        self.assertIn('time skew', checker.msg)

    # ---- Cluster name ----------------------------------------------------

    def test_cluster_name_in_output(self):
        checker = _make_checker()
        checker.parse_json(_health_payload(cluster_name='my-vault'))
        self.assertIn("Vault cluster 'my-vault'", checker.msg)


class TestGetReplicationModeHelper(unittest.TestCase):
    """Unit tests for the _get_replication_mode static helper."""

    def test_returns_value_when_present(self):
        self.assertEqual(
            cvh.CheckVaultHealth._get_replication_mode(
                {'replication_dr_mode': 'primary'}, 'replication_dr_mode'),
            'primary')

    def test_returns_none_when_absent(self):
        self.assertIsNone(
            cvh.CheckVaultHealth._get_replication_mode({}, 'replication_dr_mode'))

    def test_returns_none_when_null(self):
        self.assertIsNone(
            cvh.CheckVaultHealth._get_replication_mode(
                {'replication_dr_mode': None}, 'replication_dr_mode'))


class TestReplicationModesConstant(unittest.TestCase):
    """The public REPLICATION_MODES tuple must contain exactly the expected values."""

    def test_contains_all_modes(self):
        self.assertEqual(
            sorted(cvh.REPLICATION_MODES),
            ['disabled', 'primary', 'secondary'])


# ---------------------------------------------------------------------------
# Teardown: restore sys.modules / sys.path so other test modules are unaffected
# ---------------------------------------------------------------------------

def tearDownModule():
    for name in _REPL_MODULES:
        sys.modules.pop(name, None)
    # Restore any modules that were overwritten
    for name, mod in _orig_modules.items():
        if name in ('harisekhon', 'harisekhon.utils', 'harisekhon.nagiosplugin'):
            sys.modules[name] = mod
    sys.path[:] = _orig_path


if __name__ == '__main__':
    unittest.main()
