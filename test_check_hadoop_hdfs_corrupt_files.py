#!/usr/bin/env python3
#  coding=utf-8

"""
Tests for check_hadoop_hdfs_corrupt_files.py

Covers:
  - default behaviour (no sample paths)
  - --show-files with fewer files than limit (all shown)
  - --show-files with exactly the limit
  - --show-files with many more files than limit (omission note)
  - --show-files with 0 corrupt files (no path section emitted)
  - large-scale scenario (hundreds of corrupt files)
  - perfdata and CRITICAL status preserved in every case
"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import json
import os
import sys
import types
import unittest
from unittest.mock import patch, MagicMock

# ---------------------------------------------------------------------------
# Stub out the harisekhon library so the plugin module can be imported
# without the real pylib submodule being present.
# ---------------------------------------------------------------------------

_stub_utils = types.ModuleType('harisekhon.utils')
_stub_utils.log = MagicMock()
_stub_utils.plural = lambda n: 's' if n != 1 else ''
_stub_utils.validate_int = lambda val, name, lo, hi: None  # accept anything
_stub_utils.UnknownError = type('UnknownError', (Exception,), {})
_stub_utils.support_msg_api = lambda: 'see docs'

_stub_harisekhon = types.ModuleType('harisekhon')


class _FakeRestNagiosPlugin:
    """Minimal stand-in for RestNagiosPlugin – just enough to test parse_json."""

    def __init__(self):
        self.host = 'localhost'
        self.port = 50070
        self.msg = ''
        self._critical = False
        # pretend option store
        self._opts = {}

    # option helpers --------------------------------------------------------
    def add_opt(self, *args, **kwargs):
        pass

    def get_opt(self, name):
        return self._opts.get(name, 0)

    def add_options(self):
        pass

    def process_options(self):
        pass

    # status helpers --------------------------------------------------------
    def critical(self):
        self._critical = True

    # the real plugin calls self.main(); we don't need it in unit tests
    def main(self):
        pass


_stub_harisekhon.RestNagiosPlugin = _FakeRestNagiosPlugin

# Build the harisekhon package hierarchy
_pkg = types.ModuleType('harisekhon')
_pkg.__path__ = []  # mark as package
_pkg.utils = _stub_utils
_pkg.RestNagiosPlugin = _FakeRestNagiosPlugin

sys.modules['harisekhon'] = _pkg
sys.modules['harisekhon.utils'] = _stub_utils

# Now import the plugin under test
_srcdir = os.path.abspath(os.path.join(os.path.dirname(__file__)))
sys.path.insert(0, _srcdir)
import check_hadoop_hdfs_corrupt_files as plugin_mod  # noqa: E402
CheckHadoopHDFSCorruptFiles = plugin_mod.CheckHadoopHDFSCorruptFiles


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_jmx(file_paths):
    """Build the JMX JSON structure the plugin expects."""
    return {
        'beans': [{
            'CorruptFiles': json.dumps(file_paths)
        }]
    }


def _make_plugin(show_files=0):
    """Return a plugin instance with show_files pre-configured."""
    p = CheckHadoopHDFSCorruptFiles()
    p.show_files = show_files
    return p


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestDefaultBehaviour(unittest.TestCase):
    """Without --show-files the output must contain count + perfdata only."""

    def test_no_corrupt_files(self):
        p = _make_plugin()
        p.parse_json(_make_jmx([]))
        self.assertEqual(p.msg, 'HDFS has 0 corrupt files | hdfs_corrupt_files=0')
        self.assertFalse(p._critical)

    def test_some_corrupt_files_no_samples(self):
        paths = ['/data/file1.avro', '/data/file2.avro', '/data/file3.avro']
        p = _make_plugin()
        p.parse_json(_make_jmx(paths))
        self.assertIn('3 corrupt files', p.msg)
        self.assertIn('| hdfs_corrupt_files=3', p.msg)
        # paths must NOT appear
        for path in paths:
            self.assertNotIn(path, p.msg)
        self.assertTrue(p._critical)


class TestShowFilesAllVisible(unittest.TestCase):
    """--show-files >= number of corrupt files → all paths shown, no omission note."""

    def test_show_files_greater_than_count(self):
        paths = ['/a', '/b']
        p = _make_plugin(show_files=10)
        p.parse_json(_make_jmx(paths))
        self.assertIn("'/a'", p.msg)
        self.assertIn("'/b'", p.msg)
        self.assertNotIn('more not shown', p.msg)
        self.assertIn('| hdfs_corrupt_files=2', p.msg)
        self.assertTrue(p._critical)

    def test_show_files_equals_count(self):
        paths = ['/x', '/y', '/z']
        p = _make_plugin(show_files=3)
        p.parse_json(_make_jmx(paths))
        for path in paths:
            self.assertIn("'{0}'".format(path), p.msg)
        self.assertNotIn('more not shown', p.msg)
        self.assertIn('| hdfs_corrupt_files=3', p.msg)
        self.assertTrue(p._critical)


class TestShowFilesOmission(unittest.TestCase):
    """--show-files < number of corrupt files → samples + omission note."""

    def test_some_omitted(self):
        paths = ['/f{}'.format(i) for i in range(10)]
        p = _make_plugin(show_files=3)
        p.parse_json(_make_jmx(paths))
        # first 3 shown
        for i in range(3):
            self.assertIn("'/f{}'".format(i), p.msg)
        # rest NOT shown
        for i in range(3, 10):
            self.assertNotIn("'/f{}'".format(i), p.msg)
        self.assertIn('7 more not shown', p.msg)
        self.assertIn('| hdfs_corrupt_files=10', p.msg)
        self.assertTrue(p._critical)

    def test_show_files_one(self):
        paths = ['/only_one_shown', '/hidden1', '/hidden2']
        p = _make_plugin(show_files=1)
        p.parse_json(_make_jmx(paths))
        self.assertIn("'/only_one_shown'", p.msg)
        self.assertNotIn('/hidden1', p.msg)
        self.assertNotIn('/hidden2', p.msg)
        self.assertIn('2 more not shown', p.msg)


class TestShowFilesZeroCorrupt(unittest.TestCase):
    """--show-files set but no corrupt files → clean OK, no bracket section."""

    def test_zero_corrupt_with_show_files(self):
        p = _make_plugin(show_files=5)
        p.parse_json(_make_jmx([]))
        self.assertEqual(p.msg, 'HDFS has 0 corrupt files | hdfs_corrupt_files=0')
        self.assertNotIn('[', p.msg)
        self.assertFalse(p._critical)


class TestLargeScale(unittest.TestCase):
    """Hundreds of corrupt files – ensure output stays reasonable."""

    def _run(self, count, show_files):
        paths = ['/user/hive/warehouse/db{}.tbl/part-{:05d}.parquet'.format(i % 20, i)
                 for i in range(count)]
        p = _make_plugin(show_files=show_files)
        p.parse_json(_make_jmx(paths))
        return p, paths

    def test_500_files_show_5(self):
        p, paths = self._run(500, 5)
        # exactly 5 sample paths present
        for path in paths[:5]:
            self.assertIn("'{0}'".format(path), p.msg)
        # 6th path must NOT appear
        self.assertNotIn(paths[5], p.msg)
        self.assertIn('495 more not shown', p.msg)
        self.assertIn('| hdfs_corrupt_files=500', p.msg)
        self.assertTrue(p._critical)
        # output should be reasonably short
        # 5 paths ~60 chars each + overhead ≈ well under 1000 chars
        self.assertLess(len(p.msg), 1000)

    def test_1000_files_show_0(self):
        p, _ = self._run(1000, 0)
        self.assertIn('1000 corrupt files', p.msg)
        self.assertNotIn('[', p.msg)
        self.assertIn('| hdfs_corrupt_files=1000', p.msg)
        self.assertTrue(p._critical)

    def test_1000_files_show_10(self):
        p, paths = self._run(1000, 10)
        for path in paths[:10]:
            self.assertIn("'{0}'".format(path), p.msg)
        self.assertNotIn(paths[10], p.msg)
        self.assertIn('990 more not shown', p.msg)
        self.assertIn('| hdfs_corrupt_files=1000', p.msg)
        self.assertTrue(p._critical)

    def test_10000_files_show_3(self):
        """Extreme case – output must still be compact."""
        p, paths = self._run(10000, 3)
        for path in paths[:3]:
            self.assertIn("'{0}'".format(path), p.msg)
        self.assertIn('9997 more not shown', p.msg)
        self.assertIn('| hdfs_corrupt_files=10000', p.msg)
        self.assertTrue(p._critical)
        self.assertLess(len(p.msg), 600)


class TestPerfdataPreserved(unittest.TestCase):
    """Perfdata must always be the last segment of the message."""

    def test_perfdata_at_end_no_show_files(self):
        p = _make_plugin()
        p.parse_json(_make_jmx(['/a']))
        self.assertTrue(p.msg.endswith('| hdfs_corrupt_files=1'))

    def test_perfdata_at_end_with_show_files(self):
        p = _make_plugin(show_files=5)
        p.parse_json(_make_jmx(['/a', '/b', '/c']))
        self.assertTrue(p.msg.endswith('| hdfs_corrupt_files=3'))

    def test_perfdata_at_end_zero_files(self):
        p = _make_plugin(show_files=5)
        p.parse_json(_make_jmx([]))
        self.assertTrue(p.msg.endswith('| hdfs_corrupt_files=0'))


class TestCriticalStatusPreserved(unittest.TestCase):
    """CRITICAL must be set whenever corrupt file count > 0."""

    def test_critical_with_show_files(self):
        p = _make_plugin(show_files=2)
        p.parse_json(_make_jmx(['/a']))
        self.assertTrue(p._critical)

    def test_ok_without_corrupt_files(self):
        p = _make_plugin(show_files=2)
        p.parse_json(_make_jmx([]))
        self.assertFalse(p._critical)


if __name__ == '__main__':
    unittest.main()
