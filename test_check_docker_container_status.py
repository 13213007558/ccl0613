#!/usr/bin/env python3
# coding=utf-8
"""
Tests for check_docker_container_status.py

Covers:
  - Existing state checks (paused, restarting, dead, exitcode, error, OOMKilled)
  - New --min-uptime option (detects recently restarted containers)
  - Combination of min-uptime warning with other state warnings/criticals
"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import sys
import os
import types
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# Stub out heavy external dependencies (docker, harisekhon) so that the
# module under test can be imported without those packages installed.
# ---------------------------------------------------------------------------

# --- docker stub ---
docker_mod = types.ModuleType('docker')
docker_errors = types.ModuleType('docker.errors')
class _APIError(Exception):
    pass
docker_errors.APIError = _APIError
docker_mod.errors = docker_errors
sys.modules['docker'] = docker_mod
sys.modules['docker.errors'] = docker_errors

# --- harisekhon stub ---
harisekhon_mod = types.ModuleType('harisekhon')
harisekhon_utils_mod = types.ModuleType('harisekhon.utils')

class _CriticalError(Exception):
    pass

def _sec2human(secs):
    secs = int(secs)
    if secs < 60:
        return '{}s'.format(secs)
    mins = secs // 60
    if mins < 60:
        return '{}m {}s'.format(mins, secs % 60)
    hours = mins // 60
    return '{}h {}m {}s'.format(hours, mins % 60, secs % 60)

def _validate_chars(value, name, pattern):
    pass

def _jsonpp(obj):
    return str(obj)

_log = MagicMock()
harisekhon_utils_mod.log = _log
harisekhon_utils_mod.jsonpp = _jsonpp
harisekhon_utils_mod.CriticalError = _CriticalError
harisekhon_utils_mod.sec2human = _sec2human
harisekhon_utils_mod.validate_chars = _validate_chars

# Minimal NagiosPlugin base that tracks warning()/critical() calls
class _NagiosPlugin:
    def __init__(self):
        self._warning = False
        self._critical = False
        self.msg = ''
        self.verbose = False
        self.min_uptime = 0
        self._opts = {}

    def warning(self):
        self._warning = True

    def critical(self):
        self._critical = True

    def add_opt(self, *args, **kwargs):
        pass

    def get_opt(self, name):
        return self._opts.get(name)

    def add_options(self):
        pass

    def process_options(self):
        pass

    def main(self):
        pass

class _DockerNagiosPlugin(_NagiosPlugin):
    pass

harisekhon_mod.DockerNagiosPlugin = _DockerNagiosPlugin
harisekhon_mod.utils = harisekhon_utils_mod
sys.modules['harisekhon'] = harisekhon_mod
sys.modules['harisekhon.utils'] = harisekhon_utils_mod

# ---------------------------------------------------------------------------
# Now import the module under test
# ---------------------------------------------------------------------------
srcdir = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, srcdir)

from check_docker_container_status import CheckDockerContainerStatus  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_container_attrs(status='running', dead=False, exitcode=0, error='',
                          oom=False, restarting=False, paused=False,
                          started=None, finished='0001-01-01T00:00:00Z'):
    """Build a container.attrs dict matching Docker API shape."""
    if started is None:
        started = (datetime.now() - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%S.000000000Z')
    return {
        'State': {
            'Status': status,
            'Dead': dead,
            'ExitCode': exitcode,
            'Error': error,
            'OOMKilled': oom,
            'Restarting': restarting,
            'Paused': paused,
            'StartedAt': started,
            'FinishedAt': finished,
        }
    }


def _run_check(attrs, min_uptime=0, verbose=False):
    """Create a plugin instance, inject attrs via a mock client, run check()."""
    plugin = CheckDockerContainerStatus()
    plugin.container = 'test_container'
    plugin.min_uptime = min_uptime
    plugin.verbose = verbose

    mock_container = MagicMock()
    mock_container.attrs = attrs

    mock_client = MagicMock()
    mock_client.containers.get.return_value = mock_container

    plugin.check(mock_client)
    return plugin


# ---------------------------------------------------------------------------
# Tests – existing state checks (must not be weakened)
# ---------------------------------------------------------------------------

class TestExistingStateChecks(unittest.TestCase):
    """Ensure the original paused/restarting/dead/exited/OOMKilled logic is intact."""

    def test_running_is_ok(self):
        plugin = _run_check(_make_container_attrs())
        self.assertTrue(plugin._warning is False)
        self.assertTrue(plugin._critical is False)

    def test_paused_status_warning(self):
        plugin = _run_check(_make_container_attrs(status='paused', paused=True))
        self.assertTrue(plugin._warning)
        self.assertFalse(plugin._critical)

    def test_restarting_status_warning(self):
        plugin = _run_check(_make_container_attrs(status='restarting', restarting=True))
        self.assertTrue(plugin._warning)
        self.assertFalse(plugin._critical)

    def test_exited_status_critical(self):
        plugin = _run_check(_make_container_attrs(status='exited', exitcode=1,
                                                   finished='2024-01-01T00:00:00Z'))
        self.assertTrue(plugin._critical)

    def test_dead_critical(self):
        plugin = _run_check(_make_container_attrs(dead=True))
        self.assertTrue(plugin._critical)
        self.assertIn("dead = 'True'", plugin.msg)

    def test_nonzero_exitcode_critical(self):
        plugin = _run_check(_make_container_attrs(exitcode=137))
        self.assertTrue(plugin._critical)
        self.assertIn("exit code = '137'", plugin.msg)

    def test_error_critical(self):
        plugin = _run_check(_make_container_attrs(error='something broke'))
        self.assertTrue(plugin._critical)
        self.assertIn("error = 'something broke'", plugin.msg)

    def test_oomkilled_critical(self):
        plugin = _run_check(_make_container_attrs(oom=True))
        self.assertTrue(plugin._critical)
        self.assertIn("OOMKilled = 'True'", plugin.msg)

    def test_paused_flag_warning_when_status_not_paused(self):
        """Paused flag set but status is 'running' → warning."""
        plugin = _run_check(_make_container_attrs(status='running', paused=True))
        self.assertTrue(plugin._warning)
        self.assertIn("paused = 'True'", plugin.msg)

    def test_restarting_flag_warning_when_status_not_restarting(self):
        """Restarting flag set but status is 'running' → warning."""
        plugin = _run_check(_make_container_attrs(status='running', restarting=True))
        self.assertTrue(plugin._warning)
        self.assertIn("restarting = 'True'", plugin.msg)


# ---------------------------------------------------------------------------
# Tests – new --min-uptime behaviour
# ---------------------------------------------------------------------------

class TestMinUptime(unittest.TestCase):
    """Validate the new --min-uptime feature for detecting recently restarted containers."""

    def _started_ago(self, seconds):
        return (datetime.now() - timedelta(seconds=seconds)).strftime(
            '%Y-%m-%dT%H:%M:%S.000000000Z')

    # --- basic min-uptime ---

    def test_min_uptime_no_warn_when_long_running(self):
        """Container running for 1 hour, min-uptime=300 → no warning."""
        attrs = _make_container_attrs(started=self._started_ago(3600))
        plugin = _run_check(attrs, min_uptime=300)
        self.assertFalse(plugin._warning)
        self.assertNotIn('minimum', plugin.msg)

    def test_min_uptime_warns_when_recently_started(self):
        """Container running for 30s, min-uptime=300 → WARNING."""
        attrs = _make_container_attrs(started=self._started_ago(30))
        plugin = _run_check(attrs, min_uptime=300)
        self.assertTrue(plugin._warning)
        self.assertIn('< 300s minimum', plugin.msg)

    def test_min_uptime_message_includes_current_uptime(self):
        """WARNING message must include the current uptime so the operator knows."""
        attrs = _make_container_attrs(started=self._started_ago(10))
        plugin = _run_check(attrs, min_uptime=300)
        self.assertTrue(plugin._warning)
        self.assertIn('uptime =', plugin.msg)
        # The human uptime should mention seconds since it's very recent
        self.assertIn('< 300s minimum', plugin.msg)

    def test_min_uptime_zero_means_disabled(self):
        """min-uptime=0 (default) should never trigger a warning."""
        attrs = _make_container_attrs(started=self._started_ago(1))
        plugin = _run_check(attrs, min_uptime=0)
        self.assertFalse(plugin._warning)
        self.assertNotIn('minimum', plugin.msg)

    def test_min_uptime_not_set_means_disabled(self):
        """min-uptime=None should behave like disabled."""
        attrs = _make_container_attrs(started=self._started_ago(1))
        plugin = _run_check(attrs, min_uptime=None)
        # When min_uptime is None the check `if self.min_uptime` is falsy → no warn
        self.assertFalse(plugin._warning)

    def test_min_uptime_exact_boundary(self):
        """Uptime exactly equal to min-uptime should NOT warn (>=)."""
        attrs = _make_container_attrs(started=self._started_ago(300))
        plugin = _run_check(attrs, min_uptime=300)
        self.assertFalse(plugin._warning)

    def test_min_uptime_one_second_under_boundary(self):
        """Uptime = min_uptime - 1 should warn."""
        attrs = _make_container_attrs(started=self._started_ago(299))
        plugin = _run_check(attrs, min_uptime=300)
        self.assertTrue(plugin._warning)

    # --- interaction with existing checks ---

    def test_min_uptime_does_not_suppress_oomkilled_critical(self):
        """OOMKilled must still be CRITICAL even when min-uptime also triggers."""
        attrs = _make_container_attrs(
            started=self._started_ago(10), oom=True)
        plugin = _run_check(attrs, min_uptime=300)
        self.assertTrue(plugin._critical)
        self.assertIn("OOMKilled", plugin.msg)
        # min-uptime warning text should also be present
        self.assertIn('< 300s minimum', plugin.msg)

    def test_min_uptime_does_not_suppress_dead_critical(self):
        """Dead must still be CRITICAL even when min-uptime also triggers."""
        attrs = _make_container_attrs(
            started=self._started_ago(10), dead=True)
        plugin = _run_check(attrs, min_uptime=300)
        self.assertTrue(plugin._critical)
        self.assertIn("dead", plugin.msg)

    def test_min_uptime_does_not_suppress_exitcode_critical(self):
        """Non-zero exit code must still be CRITICAL even when min-uptime triggers."""
        attrs = _make_container_attrs(
            started=self._started_ago(10), exitcode=1)
        plugin = _run_check(attrs, min_uptime=300)
        self.assertTrue(plugin._critical)
        self.assertIn("exit code", plugin.msg)

    def test_min_uptime_does_not_suppress_error_critical(self):
        """Error must still be CRITICAL even when min-uptime triggers."""
        attrs = _make_container_attrs(
            started=self._started_ago(10), error='crash')
        plugin = _run_check(attrs, min_uptime=300)
        self.assertTrue(plugin._critical)
        self.assertIn("error = 'crash'", plugin.msg)

    def test_min_uptime_does_not_suppress_paused_warning(self):
        """Paused flag warning should still fire alongside min-uptime warning."""
        attrs = _make_container_attrs(
            started=self._started_ago(10), paused=True)
        plugin = _run_check(attrs, min_uptime=300)
        self.assertTrue(plugin._warning)
        self.assertIn("paused = 'True'", plugin.msg)
        self.assertIn('< 300s minimum', plugin.msg)

    def test_min_uptime_does_not_suppress_restarting_warning(self):
        """Restarting flag warning should still fire alongside min-uptime warning."""
        attrs = _make_container_attrs(
            started=self._started_ago(10), restarting=True)
        plugin = _run_check(attrs, min_uptime=300)
        self.assertTrue(plugin._warning)
        self.assertIn("restarting = 'True'", plugin.msg)
        self.assertIn('< 300s minimum', plugin.msg)

    # --- edge cases ---

    def test_min_uptime_with_never_started_container(self):
        """StartedAt = zero value → skip min-uptime check, no crash."""
        attrs = _make_container_attrs(started='0001-01-01T00:00:00Z')
        plugin = _run_check(attrs, min_uptime=300)
        self.assertFalse(plugin._warning)
        self.assertNotIn('minimum', plugin.msg)

    def test_verbose_shows_uptime_human_readable(self):
        """Verbose mode should include human-readable time since start."""
        attrs = _make_container_attrs(started=self._started_ago(3661))
        plugin = _run_check(attrs, verbose=True)
        self.assertIn('ago)', plugin.msg)


if __name__ == '__main__':
    unittest.main()
