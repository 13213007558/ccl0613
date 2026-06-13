#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unit tests for hbase_regions_by_size.py

Uses mock JMX responses to verify:
  - process_bean correctly parses region metrics
  - Text output (default, --human, --top, --smallest) is unchanged
  - --json output produces valid JSON with host, table, region, size fields
  - --json respects --top and --smallest
  - --json is inherited by hbase_regions_by_memstore_size.py
"""

from __future__ import absolute_import, print_function, unicode_literals

import importlib
import io
import json
import logging
import re
import sys
import types
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

# ---------------------------------------------------------------------------
# Mock the `harisekhon` package so we can import hbase_regions_by_size without
# the real pylib being present.
# ---------------------------------------------------------------------------

_mock_log = logging.getLogger('test_hbase_regions_by_size')


class _FakeCLI(object):
    """Minimal stand-in for harisekhon.CLI — only __init__ is needed."""
    def __init__(self):
        pass


class _FakeRequestHandler(object):
    def get(self, url):
        resp = MagicMock()
        resp.text = '{}'
        return resp


_harisekhon_pkg = types.ModuleType('harisekhon')
_harisekhon_pkg.CLI = _FakeCLI
_harisekhon_pkg.RequestHandler = _FakeRequestHandler

_harisekhon_utils = types.ModuleType('harisekhon.utils')
_harisekhon_utils.validate_host = lambda *a, **kw: None
_harisekhon_utils.validate_port = lambda *a, **kw: None
_harisekhon_utils.validate_chars = lambda *a, **kw: None
_harisekhon_utils.validate_int = lambda *a, **kw: None
_harisekhon_utils.UnknownError = type('UnknownError', (Exception,), {})
_harisekhon_utils.CriticalError = type('CriticalError', (Exception,), {})
_harisekhon_utils.printerr = lambda *a, **kw: None
_harisekhon_utils.log = _mock_log

_harisekhon_pkg.utils = _harisekhon_utils

sys.modules.setdefault('harisekhon', _harisekhon_pkg)
sys.modules.setdefault('harisekhon.utils', _harisekhon_utils)

# Now safe to import the module under test.
import hbase_regions_by_size as mod          # noqa: E402
import hbase_regions_by_memstore_size as memmod  # noqa: E402

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

MOCK_JMX = {
    'beans': [
        {
            'name': 'Hadoop:service=HBase,name=RegionServer,sub=Regions',
            'Namespace_default_table_myTable_region_abc123_metric_storeFileSize': 1073741824,
            'Namespace_default_table_myTable_region_def456_metric_storeFileSize': 536870912,
            'Namespace_default_table_myTable_region_ghi789_metric_storeFileSize': 2147483648,
            'Namespace_default_table_otherTbl_region_xyz000_metric_storeFileSize': 104857600,
            # Non-matching keys that must be ignored:
            'Namespace_default_table_myTable_region_abc123_metric_memStoreSize': 999,
            'someOtherBean': 0,
        }
    ]
}

# Same shape but for memstore testing
MOCK_JMX_MEMSTORE = {
    'beans': [
        {
            'name': 'Hadoop:service=HBase,name=RegionServer,sub=Regions',
            'Namespace_default_table_t1_region_r1_metric_memStoreSize': 2048,
            'Namespace_default_table_t1_region_r2_metric_memStoreSize': 4096,
        }
    ]
}


def _build_instance(namespace='default', table=None, metric='storeFileSize'):
    """Return a ready-to-use HBaseRegionsBySize instance (no CLI parsing)."""
    obj = mod.HBaseRegionsBySize.__new__(mod.HBaseRegionsBySize)
    obj.host_list = ['rs1']
    obj.port = 16030
    obj.namespace = namespace
    obj.metric = metric
    obj.stats = {}
    obj.top_n = None
    obj.count = 0

    table_chars = 'A-Za-z0-9:._-'
    tbl_pattern = table if table else '[{}]+'.format(table_chars)
    obj.table = table if table else tbl_pattern
    obj.region_regex = re.compile(
        r'^Namespace_{ns}_table_({tbl})_region_(.+)_metric_{m}'.format(
            ns=namespace, tbl=tbl_pattern, m=metric))
    return obj


def _seed_stats_from_mock(obj, host, jmx_data):
    """Feed a mock JMX dict into process_bean."""
    for bean in jmx_data['beans']:
        if bean['name'] == 'Hadoop:service=HBase,name=RegionServer,sub=Regions':
            obj.process_bean(host, bean)


@contextmanager
def _capture_stdout():
    buf = io.StringIO()
    with patch('sys.stdout', buf):
        yield buf


# ---------------------------------------------------------------------------
# Tests: process_bean
# ---------------------------------------------------------------------------

class TestProcessBean(unittest.TestCase):

    def test_parses_matching_regions(self):
        obj = _build_instance()
        _seed_stats_from_mock(obj, 'rs1', MOCK_JMX)

        # 3 entries for myTable + 1 for otherTbl = 4 tuples total
        total = sum(len(v) for v in obj.stats.values())
        self.assertEqual(total, 4)

        # Verify specific size -> (host, table, region) mapping
        self.assertIn(('rs1', 'myTable', 'abc123'), obj.stats[1073741824])
        self.assertIn(('rs1', 'myTable', 'def456'), obj.stats[536870912])
        self.assertIn(('rs1', 'myTable', 'ghi789'), obj.stats[2147483648])
        self.assertIn(('rs1', 'otherTbl', 'xyz000'), obj.stats[104857600])

    def test_ignores_non_matching_keys(self):
        obj = _build_instance()
        _seed_stats_from_mock(obj, 'rs1', MOCK_JMX)
        # memStoreSize key and someOtherBean should not appear
        for size_entries in obj.stats.values():
            for _, _, region in size_entries:
                self.assertNotIn('memStore', region)

    def test_multiple_hosts(self):
        obj = _build_instance()
        _seed_stats_from_mock(obj, 'rs1', MOCK_JMX)
        _seed_stats_from_mock(obj, 'rs2', MOCK_JMX)
        # Each host contributes 4 entries => 8 total
        total = sum(len(v) for v in obj.stats.values())
        self.assertEqual(total, 8)

    def test_table_filter(self):
        obj = _build_instance(table='myTable')
        _seed_stats_from_mock(obj, 'rs1', MOCK_JMX)
        # Only myTable regions should match (3, not 4)
        total = sum(len(v) for v in obj.stats.values())
        self.assertEqual(total, 3)
        for entries in obj.stats.values():
            for _, table, _ in entries:
                self.assertEqual(table, 'myTable')


# ---------------------------------------------------------------------------
# Tests: text output (backward compatibility)
# ---------------------------------------------------------------------------

class TestTextOutput(unittest.TestCase):

    def _make_opts(self, **overrides):
        defaults = {
            'human': False,
            'json': False,
            'smallest': False,
            'top': None,
        }
        defaults.update(overrides)
        return defaults

    def _run_text(self, opts):
        obj = _build_instance()
        obj.top_n = opts.get('top')
        obj.get_opt = lambda k: opts.get(k, False)
        _seed_stats_from_mock(obj, 'rs1', MOCK_JMX)
        buf = io.StringIO()
        with patch('sys.stdout', buf):
            try:
                obj.print_stats()
            except SystemExit:
                pass
        return buf.getvalue(), None

    def test_default_descending_order(self):
        opts = self._make_opts()
        output, _ = self._run_text(opts)
        lines = [l for l in output.splitlines() if l.strip()]
        self.assertEqual(len(lines), 4)
        # First line should contain the largest region (ghi789, 2147483648)
        self.assertIn('ghi789', lines[0])
        self.assertIn('2147483648', lines[0])
        # Last line should contain the smallest (xyz000, 104857600)
        self.assertIn('xyz000', lines[-1])

    def test_smallest_ascending_order(self):
        opts = self._make_opts(smallest=True)
        output, _ = self._run_text(opts)
        lines = [l for l in output.splitlines() if l.strip()]
        self.assertEqual(len(lines), 4)
        # First = smallest
        self.assertIn('xyz000', lines[0])
        # Last = largest
        self.assertIn('ghi789', lines[-1])

    def test_top_limits_output(self):
        opts = self._make_opts(top=2)
        output, _ = self._run_text(opts)
        lines = [l for l in output.splitlines() if l.strip()]
        # top=2 should print exactly 2 lines then sys.exit(0)
        self.assertEqual(len(lines), 2)
        # The top 2 largest: ghi789 (2G) and abc123 (1G)
        self.assertIn('ghi789', lines[0])
        self.assertIn('abc123', lines[1])

    def test_human_flag(self):
        opts = self._make_opts(human=True)
        obj = _build_instance()
        obj.get_opt = lambda k: opts.get(k, False)
        _seed_stats_from_mock(obj, 'rs1', MOCK_JMX)

        mock_humanize = MagicMock()
        mock_humanize.naturalsize = lambda x: '{}B_human'.format(x)

        buf = io.StringIO()
        with patch('sys.stdout', buf):
            with patch.dict('sys.modules', {'humanize': mock_humanize}):
                obj.print_stats()

        output = buf.getvalue()
        self.assertIn('2147483648B_human', output)
        self.assertIn('104857600B_human', output)

    def test_no_regions_exits_1(self):
        obj = _build_instance()
        obj.get_opt = lambda k: False if k != 'top' else None
        # stats is empty
        buf = io.StringIO()
        with patch('sys.stdout', buf):
            with patch('sys.exit') as mock_exit:
                obj.print_stats()
        mock_exit.assert_called_with(1)
        self.assertIn('No table regions found', buf.getvalue())


# ---------------------------------------------------------------------------
# Tests: JSON output
# ---------------------------------------------------------------------------

class TestJsonOutput(unittest.TestCase):

    def _make_opts(self, **overrides):
        defaults = {
            'human': False,
            'json': True,
            'smallest': False,
            'top': None,
        }
        defaults.update(overrides)
        return defaults

    def _run_json(self, opts):
        obj = _build_instance()
        obj.top_n = opts.get('top')
        obj.get_opt = lambda k: opts.get(k, False)
        _seed_stats_from_mock(obj, 'rs1', MOCK_JMX)
        buf = io.StringIO()
        with patch('sys.stdout', buf):
            with patch('sys.exit'):
                obj.print_stats()
        # The JSON is the first non-empty chunk; trailing print() adds a blank line
        raw = buf.getvalue()
        # Find the JSON block (everything up to the last ']' + '}')
        json_text = raw.rstrip().rsplit('\n\n', 1)[0] if '\n\n' in raw else raw.rstrip()
        return json.loads(json_text)

    def test_json_has_required_fields(self):
        data = self._run_json(self._make_opts())
        self.assertIsInstance(data, list)
        self.assertTrue(len(data) > 0)
        for entry in data:
            self.assertIn('host', entry)
            self.assertIn('table', entry)
            self.assertIn('region', entry)
            self.assertIn('size', entry)

    def test_json_size_is_raw_number(self):
        data = self._run_json(self._make_opts())
        sizes = {e['size'] for e in data}
        self.assertEqual(sizes, {2147483648, 1073741824, 536870912, 104857600})
        for entry in data:
            self.assertIsInstance(entry['size'], int)

    def test_json_host_value(self):
        data = self._run_json(self._make_opts())
        for entry in data:
            self.assertEqual(entry['host'], 'rs1')

    def test_json_descending_by_default(self):
        data = self._run_json(self._make_opts())
        sizes = [e['size'] for e in data]
        self.assertEqual(sizes, sorted(sizes, reverse=True))

    def test_json_smallest_ascending(self):
        data = self._run_json(self._make_opts(smallest=True))
        sizes = [e['size'] for e in data]
        self.assertEqual(sizes, sorted(sizes))

    def test_json_top_limits_count(self):
        data = self._run_json(self._make_opts(top=2))
        self.assertEqual(len(data), 2)
        # Should be the 2 largest
        sizes = [e['size'] for e in data]
        self.assertEqual(sizes, [2147483648, 1073741824])

    def test_json_top_smallest(self):
        data = self._run_json(self._make_opts(top=1, smallest=True))
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['size'], 104857600)
        self.assertEqual(data[0]['region'], 'xyz000')

    def test_json_table_and_region_values(self):
        data = self._run_json(self._make_opts())
        tables = {e['table'] for e in data}
        self.assertIn('myTable', tables)
        self.assertIn('otherTbl', tables)
        regions = {e['region'] for e in data}
        self.assertEqual(regions, {'abc123', 'def456', 'ghi789', 'xyz000'})

    def test_json_multiple_hosts(self):
        obj = _build_instance()
        obj.get_opt = lambda k: {'json': True, 'human': False, 'smallest': False, 'top': None}[k]
        _seed_stats_from_mock(obj, 'rs1', MOCK_JMX)
        _seed_stats_from_mock(obj, 'rs2', MOCK_JMX)
        buf = io.StringIO()
        with patch('sys.stdout', buf):
            with patch('sys.exit'):
                obj.print_stats()
        data = json.loads(buf.getvalue().rstrip().rsplit('\n\n', 1)[0])
        self.assertEqual(len(data), 8)
        hosts = {e['host'] for e in data}
        self.assertEqual(hosts, {'rs1', 'rs2'})

    def test_json_no_regions_exits_1(self):
        """Empty stats should still print error and exit(1) even in --json mode."""
        obj = _build_instance()
        obj.get_opt = lambda k: {'json': True, 'human': False, 'smallest': False, 'top': None}[k]
        buf = io.StringIO()
        with patch('sys.stdout', buf):
            with patch('sys.exit') as mock_exit:
                obj.print_stats()
        mock_exit.assert_called_with(1)
        self.assertIn('No table regions found', buf.getvalue())

    def test_json_ignores_human_flag(self):
        """--json + --human should still produce raw numeric sizes."""
        data = self._run_json(self._make_opts(human=True))
        for entry in data:
            self.assertIsInstance(entry['size'], int)


# ---------------------------------------------------------------------------
# Tests: memstore subclass inherits --json
# ---------------------------------------------------------------------------

class TestMemstoreSubclass(unittest.TestCase):

    def test_memstore_json_output(self):
        obj = memmod.HBaseRegionsByMemstoreSize.__new__(memmod.HBaseRegionsByMemstoreSize)
        obj.host_list = ['rs1']
        obj.port = 16030
        obj.namespace = 'default'
        obj.metric = 'memStoreSize'
        obj.stats = {}
        obj.top_n = None
        obj.count = 0
        table_chars = 'A-Za-z0-9:._-'
        obj.table = '[{}]+'.format(table_chars)
        obj.region_regex = re.compile(
            r'^Namespace_{ns}_table_({tbl})_region_(.+)_metric_{m}'.format(
                ns='default', tbl=obj.table, m='memStoreSize'))
        obj.get_opt = lambda k: {'json': True, 'human': False, 'smallest': False, 'top': None}[k]

        for bean in MOCK_JMX_MEMSTORE['beans']:
            obj.process_bean('rs1', bean)

        buf = io.StringIO()
        with patch('sys.stdout', buf):
            with patch('sys.exit'):
                obj.print_stats()

        data = json.loads(buf.getvalue().rstrip().rsplit('\n\n', 1)[0])
        self.assertEqual(len(data), 2)
        for entry in data:
            self.assertIn('host', entry)
            self.assertIn('table', entry)
            self.assertIn('region', entry)
            self.assertIn('size', entry)
        sizes = sorted(e['size'] for e in data)
        self.assertEqual(sizes, [2048, 4096])


# ---------------------------------------------------------------------------
# Tests: run_host integration with mocked HTTP
# ---------------------------------------------------------------------------

class TestRunHost(unittest.TestCase):

    def test_run_host_processes_jmx(self):
        obj = _build_instance()
        obj.get_opt = lambda k: False

        mock_resp = MagicMock()
        mock_resp.text = json.dumps(MOCK_JMX)

        with patch.object(mod, 'RequestHandler') as MockRH:
            MockRH.return_value.get.return_value = mock_resp
            obj.run_host('rs1', 'http://rs1:16030/jmx?qry=...')

        total = sum(len(v) for v in obj.stats.values())
        self.assertEqual(total, 4)


if __name__ == '__main__':
    unittest.main()
