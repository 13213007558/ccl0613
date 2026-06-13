#!/usr/bin/env python3
#  coding=utf-8
#
#  Unit tests for check_docker_container_status.py
#
#  These tests deliberately avoid the real 'docker' module and the 'harisekhon'
#  pylib (a git submodule that may not be checked out / installed in CI). Instead
#  they stub those modules in sys.modules and then exercise the real check()
#  logic of the plugin against fake container state, so the new --min-uptime
#  behaviour can be proven without needing a live Docker daemon.
#

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import importlib.util
import logging
import os
import sys
import types
import unittest
from datetime import datetime, timedelta


# ---------------------------------------------------------------------------
# Stub out the heavy / unavailable dependencies BEFORE importing the plugin.
# ---------------------------------------------------------------------------

def _install_fake_docker():
    docker_mod = types.ModuleType('docker')
    errors_mod = types.ModuleType('docker.errors')

    class APIError(Exception):
        pass

    errors_mod.APIError = APIError
    docker_mod.errors = errors_mod
    sys.modules['docker'] = docker_mod
    sys.modules['docker.errors'] = errors_mod


def _sec2human(secs):
    # Minimal stand-in; the assertions below never depend on this exact format,
    # only on the substrings the plugin itself constructs.
    return '{:.0f} secs'.format(float(secs))


def _validate_int(value, name, min_value=None, max_value=None):
    ival = int(value)  # raises ValueError on non-int-like input
    if min_value is not None and ival < min_value:
        raise ValueError('{} {} below minimum {}'.format(name, ival, min_value))
    if max_value is not None and ival > max_value:
        raise ValueError('{} {} above maximum {}'.format(name, ival, max_value))
    return True


def _validate_chars(value, name, chars):  # pylint: disable=unused-argument
    if value is None:
        raise ValueError('{} not defined'.format(name))
    return True


class _FakeNagiosPlugin(object):
    """Minimal stand-in for harisekhon DockerNagiosPlugin.

    Replicates the Nagios 'worst status wins' contract so the tests can prove
    that the additive --min-uptime WARNING never downgrades an existing
    CRITICAL (or otherwise masks the existing checks).
    """

    OK, WARNING, CRITICAL, UNKNOWN = 0, 1, 2, 3
    # severity ordering used to keep the worst status (critical worst)
    _SEVERITY = {OK: 0, UNKNOWN: 1, WARNING: 2, CRITICAL: 3}
    _WORD = {OK: 'OK', WARNING: 'WARNING', CRITICAL: 'CRITICAL', UNKNOWN: 'UNKNOWN'}

    def __init__(self):
        self._status_code = self.OK
        self.verbose = 0
        self._opts = {}

    def _escalate(self, code):
        if self._SEVERITY[code] > self._SEVERITY[self._status_code]:
            self._status_code = code

    def ok(self):
        pass  # OK can never override a worse status

    def warning(self):
        self._escalate(self.WARNING)

    def critical(self):
        self._escalate(self.CRITICAL)

    def unknown(self):
        self._escalate(self.UNKNOWN)

    @property
    def status(self):
        return self._WORD[self._status_code]

    # option plumbing (unused by these tests but needed for import / construction)
    def add_options(self):
        pass

    def add_opt(self, *args, **kwargs):
        pass

    def get_opt(self, name):
        return self._opts.get(name)


def _install_fake_harisekhon():
    hs = types.ModuleType('harisekhon')
    hs_utils = types.ModuleType('harisekhon.utils')

    hs_utils.log = logging.getLogger('test_check_docker_container_status')
    hs_utils.jsonpp = lambda obj: str(obj)

    class CriticalError(Exception):
        pass

    hs_utils.CriticalError = CriticalError
    hs_utils.sec2human = _sec2human
    hs_utils.validate_chars = _validate_chars
    hs_utils.validate_int = _validate_int

    hs.DockerNagiosPlugin = _FakeNagiosPlugin
    hs.utils = hs_utils

    sys.modules['harisekhon'] = hs
    sys.modules['harisekhon.utils'] = hs_utils


def _load_plugin():
    _install_fake_docker()
    _install_fake_harisekhon()
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    plugin_path = os.path.join(repo_root, 'check_docker_container_status.py')
    spec = importlib.util.spec_from_file_location('check_docker_container_status', plugin_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_PLUGIN_MODULE = _load_plugin()
CheckDockerContainerStatus = _PLUGIN_MODULE.CheckDockerContainerStatus


# ---------------------------------------------------------------------------
# Fake docker client / container plumbing
# ---------------------------------------------------------------------------

class _FakeContainer(object):
    def __init__(self, attrs):
        self.attrs = attrs


class _FakeContainers(object):
    def __init__(self, container):
        self._container = container

    def get(self, name):  # pylint: disable=unused-argument
        return self._container


class _FakeClient(object):
    def __init__(self, container):
        self.containers = _FakeContainers(container)


_FINISHED_SENTINEL = '0001-01-01T00:00:00Z'


def _iso_secs_ago(secs):
    # Use local now() to match the plugin's datetime.now() based arithmetic.
    moment = datetime.now() - timedelta(seconds=secs)
    return moment.strftime('%Y-%m-%dT%H:%M:%S.000000000Z')


def _make_state(status='running', started_secs_ago=3600, finished=_FINISHED_SENTINEL,
                dead=False, exitcode=0, error='', oom=False, restarting=False, paused=False):
    return {
        'Status': status,
        'Running': status == 'running',
        'Paused': paused,
        'Restarting': restarting,
        'OOMKilled': oom,
        'Dead': dead,
        'Pid': 1234,
        'ExitCode': exitcode,
        'Error': error,
        'StartedAt': _iso_secs_ago(started_secs_ago),
        'FinishedAt': finished,
    }


class CheckDockerContainerStatusTest(unittest.TestCase):

    def run_check(self, state, min_uptime=None, verbose=0):
        plugin = CheckDockerContainerStatus()
        plugin.container = 'test_container'
        plugin.min_uptime = min_uptime
        plugin.verbose = verbose
        client = _FakeClient(_FakeContainer({'State': state}))
        plugin.check(client)
        return plugin.status, plugin.msg

    # --- new --min-uptime behaviour ---------------------------------------

    def test_running_below_min_uptime_warns_and_reports_uptime(self):
        status, msg = self.run_check(
            _make_state(status='running', started_secs_ago=30), min_uptime=300)
        self.assertEqual(status, 'WARNING')
        # current uptime must be reported in the output
        self.assertRegex(msg, r'container up for only \d+ secs')
        self.assertIn('less than --min-uptime of 300 secs', msg)
        # existing 'started at' output is preserved
        self.assertIn("started at '", msg)

    def test_running_above_min_uptime_is_ok(self):
        status, msg = self.run_check(
            _make_state(status='running', started_secs_ago=3600), min_uptime=60)
        self.assertEqual(status, 'OK')
        self.assertNotIn('up for only', msg)
        self.assertIn("status = 'running'", msg)

    def test_running_without_option_is_ok_and_unchanged(self):
        # backwards compatibility: feature off by default
        status, msg = self.run_check(
            _make_state(status='running', started_secs_ago=5), min_uptime=None)
        self.assertEqual(status, 'OK')
        self.assertNotIn('up for only', msg)

    def test_min_uptime_zero_disables_check(self):
        status, msg = self.run_check(
            _make_state(status='running', started_secs_ago=2), min_uptime=0)
        self.assertEqual(status, 'OK')
        self.assertNotIn('up for only', msg)

    def test_verbose_running_below_min_shows_human_age_and_uptime(self):
        status, msg = self.run_check(
            _make_state(status='running', started_secs_ago=30), min_uptime=300, verbose=1)
        self.assertEqual(status, 'WARNING')
        self.assertIn('ago)', msg)            # verbose human age still emitted
        self.assertIn('container up for only', msg)

    # --- existing checks must NOT be weakened ------------------------------

    def test_paused_warns_regardless_of_min_uptime(self):
        status, msg = self.run_check(
            _make_state(status='paused', started_secs_ago=2, paused=True),
            min_uptime=99999)
        self.assertEqual(status, 'WARNING')
        self.assertIn("status = 'paused'", msg)
        # uptime branch is gated to running containers only
        self.assertNotIn('up for only', msg)

    def test_restarting_warns(self):
        status, msg = self.run_check(
            _make_state(status='restarting', started_secs_ago=2, restarting=True),
            min_uptime=99999)
        self.assertEqual(status, 'WARNING')
        self.assertIn("status = 'restarting'", msg)
        self.assertNotIn('up for only', msg)

    def test_exited_nonzero_exitcode_stays_critical_not_downgraded(self):
        # KEY test: a recently-(re)started but exited/crashed container with a
        # large --min-uptime must NOT be downgraded to WARNING or masked.
        status, msg = self.run_check(
            _make_state(status='exited', started_secs_ago=2,
                        finished=_iso_secs_ago(1), exitcode=1),
            min_uptime=99999)
        self.assertEqual(status, 'CRITICAL')
        self.assertIn("exit code = '1'", msg)
        self.assertNotIn('up for only', msg)

    def test_oomkilled_stays_critical(self):
        status, msg = self.run_check(
            _make_state(status='exited', started_secs_ago=2,
                        finished=_iso_secs_ago(1), exitcode=137, oom=True),
            min_uptime=99999)
        self.assertEqual(status, 'CRITICAL')
        self.assertIn('OOMKilled', msg)
        self.assertNotIn('up for only', msg)

    def test_dead_stays_critical(self):
        status, msg = self.run_check(
            _make_state(status='dead', started_secs_ago=2,
                        finished=_iso_secs_ago(1), dead=True),
            min_uptime=99999)
        self.assertEqual(status, 'CRITICAL')
        self.assertIn('dead', msg)
        self.assertNotIn('up for only', msg)

    def test_error_stays_critical(self):
        status, msg = self.run_check(
            _make_state(status='exited', started_secs_ago=2,
                        finished=_iso_secs_ago(1), error='boom'),
            min_uptime=99999)
        self.assertEqual(status, 'CRITICAL')
        self.assertIn("error = 'boom'", msg)


if __name__ == '__main__':
    unittest.main(verbosity=2)
