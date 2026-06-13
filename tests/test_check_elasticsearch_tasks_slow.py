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

Unit tests for check_elasticsearch_tasks_slow.py, focused on the --exclude-action / --exclude-description
planned-task exclusion logic and that the existing search / cluster / list behaviour stays intact.

These tests stub out the harisekhon framework so they run without the (submodule) pylib dependency or a
live Elasticsearch, and verify the exclusion + warning/critical counting deterministically.

Run with:

    python3 -m unittest tests/test_check_elasticsearch_tasks_slow.py

or directly:

    python3 tests/test_check_elasticsearch_tasks_slow.py

"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import contextlib
import io
import os
import re
import sys
import types
import unittest

srcdir = os.path.dirname(os.path.abspath(__file__))
repo_root = os.path.dirname(srcdir)
sys.path.insert(0, repo_root)


# Stub the harisekhon framework so the plugin module imports cleanly without the pylib submodule.
# This must happen before importing the plugin under test.
def _install_harisekhon_stubs():
    harisekhon = types.ModuleType('harisekhon')
    utils = types.ModuleType('harisekhon.utils')

    utils.ERRORS = {'OK': 0, 'WARNING': 1, 'CRITICAL': 2, 'UNKNOWN': 3, 'DEPENDENT': 4}

    def validate_regex(regex, name=''):  # pylint: disable=unused-argument
        # the real helper raises on an invalid regex; compiling is enough to mimic that for the tests
        re.compile(regex)
        return regex
    utils.validate_regex = validate_regex

    class _Log(object):
        def info(self, *args, **kwargs):
            pass

        def debug(self, *args, **kwargs):
            pass

        def warn(self, *args, **kwargs):
            pass

        def warning(self, *args, **kwargs):
            pass

        def error(self, *args, **kwargs):
            pass
    utils.log = _Log()

    class RestNagiosPlugin(object):
        def __init__(self, *args, **kwargs):
            pass

        def add_options(self, *args, **kwargs):
            pass

        def process_options(self, *args, **kwargs):
            pass

        def add_opt(self, *args, **kwargs):
            pass

        def add_thresholds(self, *args, **kwargs):
            pass

        def validate_thresholds(self, *args, **kwargs):
            pass

        def get_opt(self, name):  # pylint: disable=unused-argument
            return None

        def get_threshold(self, name):  # pylint: disable=unused-argument
            return None

        def critical(self, *args, **kwargs):
            pass

        def warning(self, *args, **kwargs):
            pass

        def usage(self, *args, **kwargs):
            # the real framework exits on usage errors
            raise SystemExit(3)

        def main(self, *args, **kwargs):
            pass
    harisekhon.RestNagiosPlugin = RestNagiosPlugin

    harisekhon.utils = utils
    sys.modules['harisekhon'] = harisekhon
    sys.modules['harisekhon.utils'] = utils


_install_harisekhon_stubs()

import check_elasticsearch_tasks_slow as plugin_module  # noqa: E402  pylint: disable=wrong-import-position

CheckElasticsearchTasksSlow = plugin_module.CheckElasticsearchTasksSlow

SECOND = 1000 * 1000 * 1000  # nanoseconds


class FakeThreshold(object):
    def __init__(self, value):
        self.value = value

    def get_simple(self):
        return self.value


def make_task(action, seconds, description=None, task_id='id1'):
    task = {
        'action': action,
        'running_time_in_nanos': int(seconds * SECOND),
        'id': task_id,
        'host': 'host1',
    }
    if description is not None:
        task['description'] = description
    return task


def make_json(tasks):
    task_map = {}
    for index, task in enumerate(tasks):
        task_map['task{0}'.format(index)] = task
    return {
        'nodes': {
            'node1': {
                'host': 'host1',
                'ip': '10.0.0.1:9300',
                'name': 'node-1',
                'tasks': task_map,
            }
        }
    }


def make_plugin(list_tasks=False, node=None, warning=10, critical=100,
                exclude_action=None, exclude_description=None):
    plugin = CheckElasticsearchTasksSlow()
    opts = {'list_tasks': list_tasks, 'node': node}
    plugin.get_opt = lambda name: opts.get(name)
    thresholds = {'warning': warning, 'critical': critical}
    plugin.get_threshold = lambda name: FakeThreshold(thresholds[name])
    plugin.status = {'critical': 0, 'warning': 0}
    plugin.critical = lambda: plugin.status.__setitem__('critical', plugin.status['critical'] + 1)
    plugin.warning = lambda: plugin.status.__setitem__('warning', plugin.status['warning'] + 1)
    if exclude_action is not None:
        plugin.exclude_action = re.compile(exclude_action, re.I)
    if exclude_description is not None:
        plugin.exclude_description = re.compile(exclude_description, re.I)
    return plugin


def make_plugin_for_options(opts):
    plugin = CheckElasticsearchTasksSlow()
    plugin.get_opt = lambda name: opts.get(name)
    return plugin


# four representative tasks: one short, one in the warning band, two in the critical band
SHORT_SEARCH = lambda: make_task('indices:data/read/search', 5, task_id='t1')
WARN_BULK = lambda: make_task('indices:data/write/bulk', 50, task_id='t2')
CRIT_SNAPSHOT = lambda: make_task('cluster:admin/snapshot/status', 200,
                                  description='snapshot [nightly-backup]', task_id='t3')
CRIT_REINDEX = lambda: make_task('indices:data/write/reindex', 300,
                                 description='reindex from src to dst', task_id='t4')


class IsExcludedTest(unittest.TestCase):

    def test_no_filters_excludes_nothing(self):
        plugin = make_plugin()
        self.assertFalse(plugin.is_excluded(CRIT_SNAPSHOT()))
        self.assertFalse(plugin.is_excluded(CRIT_REINDEX()))

    def test_exclude_action_match(self):
        plugin = make_plugin(exclude_action='snapshot')
        self.assertTrue(plugin.is_excluded(CRIT_SNAPSHOT()))
        self.assertFalse(plugin.is_excluded(WARN_BULK()))

    def test_exclude_action_is_case_insensitive(self):
        plugin = make_plugin(exclude_action='SNAPSHOT')
        self.assertTrue(plugin.is_excluded(CRIT_SNAPSHOT()))

    def test_exclude_action_missing_key_is_safe(self):
        plugin = make_plugin(exclude_action='snapshot')
        self.assertFalse(plugin.is_excluded({'running_time_in_nanos': SECOND}))

    def test_exclude_description_match(self):
        plugin = make_plugin(exclude_description='reindex')
        self.assertTrue(plugin.is_excluded(CRIT_REINDEX()))
        self.assertFalse(plugin.is_excluded(make_task('x', 1, description='search scroll')))

    def test_exclude_description_missing_key_is_safe(self):
        plugin = make_plugin(exclude_description='reindex')
        # task without a description field (eg. non-detailed response) must not blow up
        self.assertFalse(plugin.is_excluded(make_task('indices:data/write/reindex', 1)))

    def test_exclude_either_action_or_description(self):
        plugin = make_plugin(exclude_action='snapshot', exclude_description='reindex')
        self.assertTrue(plugin.is_excluded(CRIT_SNAPSHOT()))                       # action matches
        self.assertTrue(plugin.is_excluded(make_task('other', 1, description='reindex job')))  # desc matches
        self.assertFalse(plugin.is_excluded(make_task('other', 1, description='search scroll')))


class ParseJsonExclusionTest(unittest.TestCase):

    def setUp(self):
        self.json_data = make_json([SHORT_SEARCH(), WARN_BULK(), CRIT_SNAPSHOT(), CRIT_REINDEX()])

    def test_no_exclusion_is_backward_compatible(self):
        plugin = make_plugin()
        plugin.parse_json(self.json_data)
        msg = plugin.msg
        self.assertIn('Elasticsearch tasks = 4', msg)
        self.assertIn('warning 1 tasks > 10 secs', msg)
        self.assertIn('critical 2 tasks > 100 secs', msg)
        self.assertIn('num_tasks=4 warning_tasks=1 critical_tasks=2', msg)
        # default output must be unchanged: no excluded wording or perfdata label
        self.assertNotIn('excluded', msg)
        self.assertEqual(plugin.status['critical'], 1)
        self.assertEqual(plugin.status['warning'], 0)

    def test_exclude_action_removes_task_before_counting(self):
        plugin = make_plugin(exclude_action='snapshot')
        plugin.parse_json(self.json_data)
        msg = plugin.msg
        # snapshot critical task excluded -> 3 evaluated, 1 warning (bulk), 1 critical (reindex)
        self.assertIn('Elasticsearch tasks = 3', msg)
        self.assertIn(', 1 excluded', msg)
        self.assertIn('warning 1 tasks > 10 secs', msg)
        self.assertIn('critical 1 tasks > 100 secs', msg)
        self.assertIn('num_tasks=3 warning_tasks=1 critical_tasks=1 excluded_tasks=1', msg)
        self.assertEqual(plugin.status['critical'], 1)
        self.assertEqual(plugin.status['warning'], 0)

    def test_exclude_description_removes_tasks_before_counting(self):
        plugin = make_plugin(exclude_description='snapshot|reindex')
        plugin.parse_json(self.json_data)
        msg = plugin.msg
        # both critical tasks excluded by description -> 2 evaluated, 1 warning, 0 critical
        self.assertIn('Elasticsearch tasks = 2', msg)
        self.assertIn(', 2 excluded', msg)
        self.assertIn('warning 1 tasks > 10 secs', msg)
        self.assertIn('critical 0 tasks > 100 secs', msg)
        self.assertIn('num_tasks=2 warning_tasks=1 critical_tasks=0 excluded_tasks=2', msg)
        # no critical now, so warning status fires instead
        self.assertEqual(plugin.status['critical'], 0)
        self.assertEqual(plugin.status['warning'], 1)

    def test_exclude_filter_with_zero_matches_still_reports_excluded(self):
        # when a filter is configured but matches nothing, excluded=0 should still be reported
        plugin = make_plugin(exclude_action='no-such-action')
        plugin.parse_json(self.json_data)
        msg = plugin.msg
        self.assertIn('Elasticsearch tasks = 4', msg)
        self.assertIn(', 0 excluded', msg)
        self.assertIn('num_tasks=4 warning_tasks=1 critical_tasks=2 excluded_tasks=0', msg)
        self.assertEqual(plugin.status['critical'], 1)

    def test_exclude_combined_action_and_description(self):
        plugin = make_plugin(exclude_action='snapshot', exclude_description='reindex')
        plugin.parse_json(self.json_data)
        msg = plugin.msg
        # snapshot excluded by action, reindex excluded by description -> 2 evaluated
        self.assertIn('Elasticsearch tasks = 2', msg)
        self.assertIn(', 2 excluded', msg)
        self.assertIn('num_tasks=2 warning_tasks=1 critical_tasks=0 excluded_tasks=2', msg)


class ProcessOptionsTest(unittest.TestCase):

    def test_description_filter_requests_detailed(self):
        plugin = make_plugin_for_options({'exclude_description': 'reindex.*'})
        plugin.process_options()
        self.assertEqual(plugin.path, '/_tasks?detailed')
        self.assertIsNotNone(plugin.exclude_description)
        self.assertIsNone(plugin.exclude_action)

    def test_action_filter_does_not_request_detailed(self):
        plugin = make_plugin_for_options({'exclude_action': 'snapshot.*'})
        plugin.process_options()
        self.assertNotIn('detailed', plugin.path)
        self.assertIsNotNone(plugin.exclude_action)
        self.assertIsNone(plugin.exclude_description)

    def test_cluster_tasks_with_description_filter(self):
        plugin = make_plugin_for_options({'cluster_tasks': True, 'exclude_description': 'snapshot'})
        plugin.process_options()
        self.assertEqual(plugin.path, '/_tasks?actions=cluster:*&detailed')

    def test_list_tasks_still_requests_detailed(self):
        plugin = make_plugin_for_options({'list_tasks': True})
        plugin.process_options()
        self.assertIn('detailed', plugin.path)

    def test_search_and_cluster_remain_mutually_exclusive(self):
        plugin = make_plugin_for_options({'search_tasks': True, 'cluster_tasks': True})
        self.assertRaises(SystemExit, plugin.process_options)


class ListTasksCompatibilityTest(unittest.TestCase):

    def test_list_tasks_prints_and_exits_unknown(self):
        plugin = make_plugin(list_tasks=True)
        json_data = make_json([CRIT_SNAPSHOT(), CRIT_REINDEX()])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                plugin.parse_json(json_data)
        self.assertEqual(ctx.exception.code, 3)
        output = buf.getvalue()
        self.assertIn('Elasticsearch', output)
        self.assertIn('Action', output)
        self.assertIn('Description', output)


if __name__ == '__main__':
    unittest.main()
