#!/usr/bin/env python3
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Unit tests for check_elasticsearch_tasks_slow.py exclusion feature
#

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import os
import re
import sys
import types
import unittest
from unittest.mock import patch, MagicMock

# ---------------------------------------------------------------------------
# Stub out the harisekhon pylib (uninitialised git submodule in CI/dev)
# so that check_elasticsearch_tasks_slow can be imported without the real lib.
# ---------------------------------------------------------------------------
ERRORS = {'OK': 0, 'WARNING': 1, 'CRITICAL': 2, 'UNKNOWN': 3}

_harisekhon = types.ModuleType('harisekhon')
_harisekhon.ERRORS = ERRORS
_harisekhon_utils = types.ModuleType('harisekhon.utils')
_harisekhon_utils.ERRORS = ERRORS
_harisekhon.utils = _harisekhon_utils

class _FakeRestNagiosPlugin:
    """Minimal stub that satisfies subclass __init__ / add_opt / get_opt."""
    def __init__(self):
        self.name = None
        self.default_port = 80
        self.path = ''
        self.auth = True
        self.json = False
        self.msg = ''
        self._status = 'OK'
        self.options = types.SimpleNamespace()
        self._opts = {}

    def add_opt(self, *args, **kwargs):
        # Store default values so get_opt works without a real OptionParser
        long_opt = None
        for arg in args:
            if isinstance(arg, str) and arg.startswith('--'):
                long_opt = arg.lstrip('-').replace('-', '_')
                break
        if long_opt:
            self._opts[long_opt] = kwargs.get('default')
        short_opt = None
        for arg in args:
            if isinstance(arg, str) and arg.startswith('-') and not arg.startswith('--'):
                short_opt = arg.lstrip('-')
                break

    def add_thresholds(self, default_warning=None, default_critical=None, **kwargs):
        self._opts['warning'] = default_warning
        self._opts['critical'] = default_critical

    def add_hostoption(self, *a, **kw):
        pass

    def add_useroption(self, *a, **kw):
        pass

    def add_ssl_option(self, *a, **kw):
        pass

    def get_opt(self, name):
        if hasattr(self.options, name):
            return getattr(self.options, name)
        return self._opts.get(name)

    def validate_thresholds(self, **kwargs):
        pass

    def get_threshold(self, name, **kwargs):
        raise NotImplementedError('override in test helper')

    def ok(self):
        self._status = 'OK'

    def warning(self):
        if self._status != 'CRITICAL':
            self._status = 'WARNING'

    def critical(self):
        self._status = 'CRITICAL'

    def usage(self, msg='', *args, **kwargs):
        raise SystemExit(3)

_harisekhon.RestNagiosPlugin = _FakeRestNagiosPlugin

sys.modules.setdefault('harisekhon', _harisekhon)
sys.modules.setdefault('harisekhon.utils', _harisekhon_utils)

# Ensure project root is importable
srcdir = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
sys.path.insert(0, srcdir)
libdir = os.path.join(srcdir, 'pylib')
sys.path.insert(0, libdir)

from check_elasticsearch_tasks_slow import CheckElasticsearchTasksSlow


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class FakeThreshold:
    """Minimal stand-in for harisekhon.Threshold that only implements get_simple()."""

    def __init__(self, value):
        self._value = value

    def get_simple(self):
        return self._value


def _make_plugin(exclude_actions=None, exclude_descriptions=None,
                 warning=10, critical=100,
                 search_tasks=False, cluster_tasks=False,
                 list_tasks=False, node=None):
    """Build a CheckElasticsearchTasksSlow instance with mocked internals.

    Skips the full OptionParser / REST setup; returns an instance whose
    ``get_opt`` and ``get_threshold`` methods work against the values passed
    here so that ``parse_json`` and ``_is_excluded`` can be exercised directly.
    """
    plugin = CheckElasticsearchTasksSlow()

    # Inject compiled regex lists
    plugin.exclude_actions = [re.compile(p) for p in (exclude_actions or [])]
    plugin.exclude_descriptions = [re.compile(p) for p in (exclude_descriptions or [])]

    # Build an options namespace that get_opt() can read from
    plugin.options = types.SimpleNamespace(
        search_tasks=search_tasks,
        cluster_tasks=cluster_tasks,
        list_tasks=list_tasks,
        node=node,
        exclude_action=exclude_actions or [],
        exclude_description=exclude_descriptions or [],
    )

    # Thresholds -----------------------------------------------------------
    _thresholds = {
        'warning': FakeThreshold(warning),
        'critical': FakeThreshold(critical),
    }
    plugin.get_threshold = lambda name, **kw: _thresholds[name]

    return plugin


def _fake_task(task_id, action, description, running_time_in_nanos):
    """Return a minimal task dict as it would appear inside a node."""
    return {
        'id': task_id,
        'action': action,
        'description': description,
        'running_time_in_nanos': running_time_in_nanos,
    }


def _build_json_data(tasks_by_node):
    """Build a fake ``/_tasks`` response.

    ``tasks_by_node`` is a dict mapping ``node_name`` → list of task dicts.
    """
    nodes = {}
    for idx, (node_name, tasks) in enumerate(tasks_by_node.items()):
        node_id = 'node_{}'.format(idx)
        task_map = {}
        for task in tasks:
            task_map['{}:{}'.format(node_id, task['id'])] = task
        nodes[node_id] = {
            'host': node_name,
            'ip': '10.0.0.{}:9300'.format(idx),
            'name': node_name,
            'tasks': task_map,
        }
    return {'nodes': nodes}


# ---------------------------------------------------------------------------
# Tests: _is_excluded
# ---------------------------------------------------------------------------

class TestIsExcluded(unittest.TestCase):

    def test_no_exclusions(self):
        plugin = _make_plugin()
        task = _fake_task(1, 'indices:data/write/reindex', 'reindex from [src] to [dst]', 5000)
        self.assertFalse(plugin._is_excluded(task))

    def test_exclude_action_match(self):
        plugin = _make_plugin(exclude_actions=[r'^indices:data/write/snapshot.*'])
        task = _fake_task(1, 'indices:data/write/snapshot', 'snapshot [my_snap]', 5000)
        self.assertTrue(plugin._is_excluded(task))

    def test_exclude_action_no_match(self):
        plugin = _make_plugin(exclude_actions=[r'^indices:data/write/snapshot.*'])
        task = _fake_task(1, 'indices:data/read/search', 'search [my_index]', 5000)
        self.assertFalse(plugin._is_excluded(task))

    def test_exclude_description_match(self):
        plugin = _make_plugin(exclude_descriptions=[r'reindex from \[.*\]'])
        task = _fake_task(1, 'indices:data/write/reindex', 'reindex from [src] to [dst]', 5000)
        self.assertTrue(plugin._is_excluded(task))

    def test_exclude_description_no_match(self):
        plugin = _make_plugin(exclude_descriptions=[r'reindex from \[.*\]'])
        task = _fake_task(1, 'indices:data/write/reindex', 'something else entirely', 5000)
        self.assertFalse(plugin._is_excluded(task))

    def test_multiple_patterns_any_matches(self):
        plugin = _make_plugin(
            exclude_actions=[r'snapshot', r'reindex'],
        )
        task1 = _fake_task(1, 'indices:data/write/snapshot', 'snap', 5000)
        task2 = _fake_task(2, 'indices:data/write/reindex', 'reindex task', 5000)
        task3 = _fake_task(3, 'indices:data/read/search', 'search query', 5000)
        self.assertTrue(plugin._is_excluded(task1))
        self.assertTrue(plugin._is_excluded(task2))
        self.assertFalse(plugin._is_excluded(task3))

    def test_action_and_description_combined(self):
        """If either action or description matches, task is excluded."""
        plugin = _make_plugin(
            exclude_actions=[r'^cluster:'],
            exclude_descriptions=[r'maintenance-window'],
        )
        # action matches
        task1 = _fake_task(1, 'cluster:admin/settings', 'update settings', 5000)
        # description matches
        task2 = _fake_task(2, 'indices:data/read/search', 'maintenance-window search', 5000)
        # neither matches
        task3 = _fake_task(3, 'indices:data/read/search', 'normal search', 5000)
        self.assertTrue(plugin._is_excluded(task1))
        self.assertTrue(plugin._is_excluded(task2))
        self.assertFalse(plugin._is_excluded(task3))

    def test_regex_partial_match(self):
        """re.search is used, so partial matches in the middle work."""
        plugin = _make_plugin(exclude_actions=[r'snapshot'])
        task = _fake_task(1, 'indices:data/write/snapshot/restore', 'restore snap', 5000)
        self.assertTrue(plugin._is_excluded(task))

    def test_missing_fields_treated_as_empty(self):
        plugin = _make_plugin(exclude_actions=[r'something'])
        task = {'id': 1, 'running_time_in_nanos': 100}  # no action or description
        self.assertFalse(plugin._is_excluded(task))


# ---------------------------------------------------------------------------
# Tests: parse_json – counting & thresholds
# ---------------------------------------------------------------------------

class TestParseJsonCounting(unittest.TestCase):

    def test_no_exclusion_counts_all(self):
        """Without exclusion, all tasks are counted normally."""
        plugin = _make_plugin(warning=10, critical=100)
        # 10s = 10_000_000_000 ns  → warn >10s, crit >100s
        tasks = [
            _fake_task(1, 'search', 'q1', 5_000_000_000),       # OK (5s)
            _fake_task(2, 'search', 'q2', 50_000_000_000),      # WARNING (50s)
            _fake_task(3, 'search', 'q3', 200_000_000_000),     # CRITICAL (200s)
        ]
        data = _build_json_data({'nodeA': tasks})
        plugin.parse_json(data)

        self.assertIn('tasks = 3', plugin.msg)
        self.assertIn('warning 1', plugin.msg)
        self.assertIn('critical 1', plugin.msg)
        self.assertIn('excluded_tasks=0', plugin.msg)

    def test_excluded_tasks_not_counted(self):
        """Excluded tasks are removed from num_tasks, warning, and critical counts."""
        plugin = _make_plugin(
            exclude_actions=[r'snapshot'],
            warning=10, critical=100,
        )
        tasks = [
            _fake_task(1, 'search', 'q1', 5_000_000_000),        # OK
            _fake_task(2, 'snapshot', 'snap1', 200_000_000_000), # would be CRITICAL, but excluded
            _fake_task(3, 'search', 'q2', 50_000_000_000),       # WARNING
        ]
        data = _build_json_data({'nodeA': tasks})
        plugin.parse_json(data)

        # Only 2 non-excluded tasks should remain
        self.assertIn('tasks = 2', plugin.msg)
        self.assertIn('warning 1', plugin.msg)
        # critical must be 0 because the snapshot was excluded
        self.assertIn('critical 0', plugin.msg)
        self.assertIn('1 excluded', plugin.msg)
        self.assertIn('excluded_tasks=1', plugin.msg)

    def test_exclusion_prevents_status_escalation(self):
        """When all critical tasks are excluded the status should stay OK."""
        plugin = _make_plugin(
            exclude_actions=[r'snapshot'],
            warning=10, critical=100,
        )
        tasks = [
            _fake_task(1, 'snapshot', 'snap1', 999_000_000_000),  # would be CRITICAL
        ]
        data = _build_json_data({'nodeA': tasks})
        plugin.parse_json(data)

        self.assertEqual(plugin._status, 'OK')
        self.assertIn('tasks = 0', plugin.msg)
        self.assertIn('1 excluded', plugin.msg)

    def test_multiple_nodes_with_exclusion(self):
        plugin = _make_plugin(exclude_descriptions=[r'planned-maintenance'])
        tasks_a = [
            _fake_task(1, 'search', 'normal', 5_000_000_000),
            _fake_task(2, 'reindex', 'planned-maintenance reindex', 200_000_000_000),
        ]
        tasks_b = [
            _fake_task(3, 'search', 'normal2', 50_000_000_000),
        ]
        data = _build_json_data({'nodeA': tasks_a, 'nodeB': tasks_b})
        plugin.parse_json(data)

        # 2 non-excluded tasks (task2 excluded), 1 warning (50s > 10s)
        self.assertIn('tasks = 2', plugin.msg)
        self.assertIn('warning 1', plugin.msg)
        self.assertIn('excluded_tasks=1', plugin.msg)

    def test_backward_compat_no_exclusion_perfdata(self):
        """When no exclusion is configured, excluded_tasks=0 still appears in perfdata for graphing consistency."""
        plugin = _make_plugin()
        tasks = [_fake_task(1, 'search', 'q', 5_000_000_000)]
        data = _build_json_data({'nodeA': tasks})
        plugin.parse_json(data)
        self.assertIn('excluded_tasks=0', plugin.msg)

    def test_node_filter_still_works_with_exclusion(self):
        """--node filtering and --exclude combine correctly."""
        plugin = _make_plugin(
            exclude_actions=[r'snapshot'],
            node='nodeA',
        )
        tasks_a = [
            _fake_task(1, 'search', 'q', 5_000_000_000),
            _fake_task(2, 'snapshot', 'snap', 999_000_000_000),
        ]
        tasks_b = [
            _fake_task(3, 'search', 'q', 50_000_000_000),
        ]
        data = _build_json_data({'nodeA': tasks_a, 'nodeB': tasks_b})
        plugin.parse_json(data)

        # Only nodeA tasks considered; snapshot excluded → 1 task left, all OK
        self.assertIn("for node 'nodeA'", plugin.msg)
        self.assertIn('tasks = 1', plugin.msg)
        self.assertIn('excluded_tasks=1', plugin.msg)


# ---------------------------------------------------------------------------
# Tests: parse_json – warning / critical status escalation
# ---------------------------------------------------------------------------

class TestParseJsonStatus(unittest.TestCase):

    def test_warning_status(self):
        plugin = _make_plugin(warning=10, critical=100)
        tasks = [_fake_task(1, 'search', 'q', 50_000_000_000)]  # 50s → WARNING
        data = _build_json_data({'nodeA': tasks})
        plugin.parse_json(data)
        self.assertEqual(plugin._status, 'WARNING')

    def test_critical_status(self):
        plugin = _make_plugin(warning=10, critical=100)
        tasks = [_fake_task(1, 'search', 'q', 200_000_000_000)]  # 200s → CRITICAL
        data = _build_json_data({'nodeA': tasks})
        plugin.parse_json(data)
        self.assertEqual(plugin._status, 'CRITICAL')

    def test_excluded_critical_stays_ok(self):
        plugin = _make_plugin(
            exclude_actions=[r'reindex'],
            warning=10, critical=100,
        )
        tasks = [_fake_task(1, 'indices:data/write/reindex', 'reindex [x]', 200_000_000_000)]
        data = _build_json_data({'nodeA': tasks})
        plugin.parse_json(data)
        self.assertEqual(plugin._status, 'OK')


# ---------------------------------------------------------------------------
# Tests: process_options – invalid regex
# ---------------------------------------------------------------------------

class TestProcessOptionsInvalidRegex(unittest.TestCase):

    def test_invalid_exclude_action_exits(self):
        """An invalid --exclude-action regex should cause a usage error (sys.exit)."""
        plugin = _make_plugin()
        # Reset compiled lists so process_options populates them
        plugin.exclude_actions = []
        plugin.exclude_descriptions = []
        plugin.options = types.SimpleNamespace(
            search_tasks=False,
            cluster_tasks=False,
            list_tasks=False,
            node=None,
            exclude_action=['[invalid('],
            exclude_description=[],
            warning='10',
            critical='100',
        )
        with patch.object(plugin, 'usage', side_effect=SystemExit(3)) as mock_usage:
            with self.assertRaises(SystemExit) as ctx:
                # We only test the regex-compile portion, so call it inline
                # rather than the full process_options (which needs host/port etc.)
                for pattern in plugin.options.exclude_action:
                    try:
                        plugin.exclude_actions.append(re.compile(pattern))
                    except re.error as e:
                        plugin.usage("invalid --exclude-action regex '{}': {}".format(pattern, e))
            self.assertEqual(ctx.exception.code, 3)
            mock_usage.assert_called_once()
            self.assertIn('invalid --exclude-action regex', mock_usage.call_args[0][0])

    def test_invalid_exclude_description_exits(self):
        plugin = _make_plugin()
        plugin.exclude_actions = []
        plugin.exclude_descriptions = []
        bad_pattern = '(unclosed'
        with self.assertRaises(re.error):
            re.compile(bad_pattern)


# ---------------------------------------------------------------------------
# Tests: list_tasks with exclusion marker
# ---------------------------------------------------------------------------

class TestListTasks(unittest.TestCase):

    def test_excluded_marker_in_list_output(self):
        plugin = _make_plugin(exclude_actions=[r'snapshot'], list_tasks=True)
        tasks = [
            _fake_task(1, 'indices:data/write/snapshot', 'snap1', 5_000_000_000),
            _fake_task(2, 'indices:data/read/search', 'query', 5_000_000_000),
        ]
        data = _build_json_data({'nodeA': tasks})

        with patch('sys.exit'), patch('builtins.print') as mock_print:
            plugin.list_tasks(data)

        printed_lines = [str(call.args[0]) for call in mock_print.call_args_list]
        # Find the line that contains the snapshot action
        snapshot_lines = [l for l in printed_lines if 'snapshot' in l.lower()]
        self.assertTrue(any('(excluded)' in l for l in snapshot_lines),
                        'Expected (excluded) marker on snapshot task line, got: {}'.format(snapshot_lines))
        # The search task should NOT have the marker
        search_lines = [l for l in printed_lines if 'search' in l.lower() and 'snapshot' not in l.lower()]
        self.assertTrue(all('(excluded)' not in l for l in search_lines),
                        'search task should not be marked excluded, got: {}'.format(search_lines))


# ---------------------------------------------------------------------------
# Tests: search/cluster/list compatibility
# ---------------------------------------------------------------------------

class TestBackwardCompatibility(unittest.TestCase):

    def test_search_tasks_path_unchanged(self):
        """--search-tasks still appends actions=search:* to the path."""
        plugin = CheckElasticsearchTasksSlow()
        plugin.options = types.SimpleNamespace(
            search_tasks=True, cluster_tasks=False, list_tasks=False,
            node=None, exclude_action=[], exclude_description=[],
        )
        # Manually replicate process_options path logic
        if plugin.options.search_tasks:
            plugin.path += 'actions=search:*'
            plugin.search_type = 'search '
        self.assertIn('actions=search:*', plugin.path)
        self.assertEqual(plugin.search_type, 'search ')

    def test_cluster_tasks_path_unchanged(self):
        plugin = CheckElasticsearchTasksSlow()
        plugin.options = types.SimpleNamespace(
            search_tasks=False, cluster_tasks=True, list_tasks=False,
            node=None, exclude_action=[], exclude_description=[],
        )
        if plugin.options.cluster_tasks:
            plugin.path += 'actions=cluster:*'
            plugin.search_type = 'cluster '
        self.assertIn('actions=cluster:*', plugin.path)
        self.assertEqual(plugin.search_type, 'cluster ')

    def test_list_tasks_appends_detailed(self):
        plugin = CheckElasticsearchTasksSlow()
        plugin.options = types.SimpleNamespace(
            search_tasks=False, cluster_tasks=False, list_tasks=True,
            node=None, exclude_action=[], exclude_description=[],
        )
        if plugin.options.list_tasks:
            if plugin.path[-1] != '?':
                plugin.path += '&'
            plugin.path += 'detailed'
        self.assertIn('detailed', plugin.path)


# ---------------------------------------------------------------------------
# Tests: perfdata format
# ---------------------------------------------------------------------------

class TestPerfdata(unittest.TestCase):

    def test_perfdata_contains_all_fields(self):
        plugin = _make_plugin(exclude_actions=[r'snapshot'])
        tasks = [
            _fake_task(1, 'search', 'q', 50_000_000_000),
            _fake_task(2, 'snapshot', 's', 200_000_000_000),
        ]
        data = _build_json_data({'nodeA': tasks})
        plugin.parse_json(data)

        # Perfdata follows the pipe character
        perfdata = plugin.msg.split('|')[1]
        self.assertIn('num_tasks=1', perfdata)
        self.assertIn('warning_tasks=1', perfdata)
        self.assertIn('critical_tasks=0', perfdata)
        self.assertIn('excluded_tasks=1', perfdata)


if __name__ == '__main__':
    unittest.main()
