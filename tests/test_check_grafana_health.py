#!/usr/bin/env python3
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  https://github.com/HariSekhon/Nagios-Plugins
#
#  License: see accompanying Hari Sekhon LICENSE file
#

"""

Unit tests for check_grafana_health.py - focused on the numeric version comparison
(eg. 9.5 must be treated as LESS than 10.0, which a naive string compare gets wrong)
and the wiring of the version-range check into parse_json.

These tests stub out the 'harisekhon' pylib (a git submodule that may be empty) so they
run standalone without Docker or a live Grafana:

    python3 -m unittest tests/test_check_grafana_health.py -v

"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import os
import re
import sys
import types
import unittest

# ============================================================================
# Stub out the harisekhon pylib *before* importing the plugin so that
#   `from harisekhon.utils import ...` / `from harisekhon import RestNagiosPlugin`
# succeed even when the submodule is not checked out.
# ============================================================================


class _StubUnknownError(Exception):
    pass


class _StubRestNagiosPlugin(object):
    # the real base provides these; no-ops are enough for unit testing parse_json
    def __init__(self, *args, **kwargs):
        pass

    def critical(self):
        pass

    def warning(self):
        pass


def _noop(*args, **kwargs):
    pass


_stub_harisekhon = types.ModuleType('harisekhon')
_stub_harisekhon.RestNagiosPlugin = _StubRestNagiosPlugin

_stub_utils = types.ModuleType('harisekhon.utils')
_stub_utils.log = types.SimpleNamespace(
    info=_noop, debug=_noop, warning=_noop, error=_noop, critical=_noop,
    isEnabledFor=lambda *a, **k: False,
)
_stub_utils.UnknownError = _StubUnknownError
# lax version validator: accepts plain dotted-numeric versions, rejects junk/empty
_stub_utils.isVersionLax = lambda v: bool(re.match(r'\d+(\.\d+)*$', str(v)))
_stub_utils.support_msg_api = lambda: 'support msg'

sys.modules['harisekhon'] = _stub_harisekhon
sys.modules['harisekhon.utils'] = _stub_utils

# make the repo root (parent of this tests/ dir) importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# pylint: disable=wrong-import-position
import check_grafana_health as cg  # noqa: E402


class TestVersionParsing(unittest.TestCase):

    def test_parse_basic(self):
        self.assertEqual(cg.parse_version('9.5'), (9, 5))
        self.assertEqual(cg.parse_version('10.0'), (10, 0))
        self.assertEqual(cg.parse_version('10'), (10,))
        self.assertEqual(cg.parse_version('9.5.1'), (9, 5, 1))

    def test_parse_strips_and_ignores_suffix(self):
        self.assertEqual(cg.parse_version(' 10.2.3 '), (10, 2, 3))
        # leading numeric portion only; suffixes such as -rc1 are ignored
        self.assertEqual(cg.parse_version('10.2.3-rc1'), (10, 2, 3))

    def test_parse_invalid_raises(self):
        for bad in ('', 'abc', 'v10'):
            with self.assertRaises(ValueError):
                cg.parse_version(bad)


class TestVersionOrdering(unittest.TestCase):

    def test_naive_string_compare_is_wrong(self):
        # documents exactly the trap these helpers exist to avoid:
        # as strings, '9.5' sorts AFTER '10.0' because '9' > '1'
        self.assertTrue('9.5' > '10.0')
        # numeric parsing gives the correct ordering
        self.assertTrue(cg.parse_version('9.5') < cg.parse_version('10.0'))

    def test_version_ge(self):
        self.assertTrue(cg.version_ge('10.0', '9.5'))     # 10.0 >= 9.5
        self.assertFalse(cg.version_ge('9.5', '10.0'))    # 9.5 is NOT >= 10.0
        self.assertTrue(cg.version_ge('10.0', '10.0'))    # inclusive
        self.assertTrue(cg.version_ge('10', '10.0'))      # padding: 10 == 10.0
        self.assertTrue(cg.version_ge('9.5.1', '9.5'))    # 9.5.1 >= 9.5
        self.assertFalse(cg.version_ge('9.4.9', '9.5'))   # 9.4.9 < 9.5

    def test_version_le(self):
        self.assertTrue(cg.version_le('9.5', '10.0'))     # 9.5 <= 10.0
        self.assertFalse(cg.version_le('10.0', '9.5'))    # 10.0 is NOT <= 9.5
        self.assertTrue(cg.version_le('10.0', '10.0'))    # inclusive
        self.assertTrue(cg.version_le('10.0', '10'))      # padding: 10.0 == 10
        self.assertFalse(cg.version_le('9.5.1', '9.5'))   # 9.5.1 > 9.5


class TestVersionInRange(unittest.TestCase):

    def test_min_only(self):
        self.assertTrue(cg.version_in_range('10.0', minimum='9.5'))
        self.assertFalse(cg.version_in_range('9.4', minimum='9.5'))
        self.assertTrue(cg.version_in_range('9.5', minimum='9.5'))

    def test_max_only(self):
        self.assertTrue(cg.version_in_range('9.5', maximum='10.0'))
        self.assertFalse(cg.version_in_range('10.1', maximum='10.0'))
        self.assertTrue(cg.version_in_range('10.0', maximum='10.0'))

    def test_both_bounds(self):
        self.assertTrue(cg.version_in_range('10.0', minimum='9.5', maximum='11.0'))
        self.assertFalse(cg.version_in_range('9.4', minimum='9.5', maximum='11.0'))
        self.assertFalse(cg.version_in_range('11.5', minimum='9.5', maximum='11.0'))
        # boundaries are inclusive on both ends
        self.assertTrue(cg.version_in_range('9.5', minimum='9.5', maximum='11.0'))
        self.assertTrue(cg.version_in_range('11.0', minimum='9.5', maximum='11.0'))


class TestFormatExpectedRange(unittest.TestCase):

    def test_format(self):
        self.assertEqual(cg.format_expected_range('9.5', '11.0'), 'within 9.5 - 11.0')
        self.assertEqual(cg.format_expected_range('9.5', None), '>= 9.5')
        self.assertEqual(cg.format_expected_range(None, '11.0'), '<= 11.0')


def _make_plugin(minimum=None, maximum=None):
    """Build a plugin instance with critical()/warning() replaced by call recorders."""
    plugin = cg.CheckGrafanaHealth()
    plugin.expected_version_min = minimum
    plugin.expected_version_max = maximum
    calls = {'critical': 0, 'warning': 0}
    plugin.critical = lambda: calls.__setitem__('critical', calls['critical'] + 1)
    plugin.warning = lambda: calls.__setitem__('warning', calls['warning'] + 1)
    return plugin, calls


class TestParseJsonWiring(unittest.TestCase):

    def test_below_baseline_is_critical(self):
        plugin, calls = _make_plugin(minimum='9.5')
        plugin.parse_json({'database': 'ok', 'version': '9.4.0'})
        self.assertEqual(calls['critical'], 1)
        self.assertEqual(calls['warning'], 0)
        self.assertIn('version = 9.4.0', plugin.msg)
        self.assertIn('>= 9.5', plugin.msg)

    def test_in_range_is_ok(self):
        plugin, calls = _make_plugin(minimum='9.5', maximum='11.0')
        plugin.parse_json({'database': 'ok', 'version': '10.1.0'})
        self.assertEqual(calls['critical'], 0)
        self.assertEqual(calls['warning'], 0)
        self.assertIn('version = 10.1.0', plugin.msg)
        self.assertIn('within 9.5 - 11.0', plugin.msg)

    def test_above_max_is_warning(self):
        plugin, calls = _make_plugin(maximum='11.0')
        plugin.parse_json({'database': 'ok', 'version': '12.0'})
        self.assertEqual(calls['warning'], 1)
        self.assertEqual(calls['critical'], 0)
        self.assertIn('<= 11.0', plugin.msg)

    def test_below_min_takes_precedence_over_above_max_is_impossible(self):
        # min<=max is enforced in process_options; here just confirm a value at the
        # exact minimum boundary passes (inclusive) with both bounds set
        plugin, calls = _make_plugin(minimum='9.5', maximum='11.0')
        plugin.parse_json({'database': 'ok', 'version': '9.5'})
        self.assertEqual(calls['critical'], 0)
        self.assertEqual(calls['warning'], 0)

    def test_database_not_ok_still_critical(self):
        # existing behaviour must be preserved regardless of version options
        plugin, calls = _make_plugin(minimum='9.5')
        plugin.parse_json({'database': 'failing', 'version': '10.0'})
        self.assertGreaterEqual(calls['critical'], 1)
        self.assertIn("expected 'ok'", plugin.msg)

    def test_no_version_options_leaves_output_unchanged(self):
        # backward compatibility: without bounds, no expected-range text is added
        plugin, calls = _make_plugin()
        plugin.parse_json({'database': 'ok', 'version': '10.0'})
        self.assertEqual(calls['critical'], 0)
        self.assertEqual(calls['warning'], 0)
        self.assertEqual(plugin.msg, 'Grafana and database health = ok, version = 10.0')
        self.assertNotIn('expected version', plugin.msg)

    def test_unrecognized_version_with_range_raises(self):
        plugin, _ = _make_plugin(minimum='9.5')
        with self.assertRaises(cg.UnknownError):
            plugin.parse_json({'database': 'ok', 'version': 'not-a-version'})


if __name__ == '__main__':
    unittest.main()
