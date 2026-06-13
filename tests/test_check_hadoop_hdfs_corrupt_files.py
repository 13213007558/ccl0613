#!/usr/bin/env python3
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Unit tests for check_hadoop_hdfs_corrupt_files.py
#
#  These tests deliberately avoid the harisekhon pylib submodule (which is not
#  checked out in all environments and would otherwise require a live NameNode).
#  We stub the framework so the corrupt-file sampling / truncation logic can be
#  exercised deterministically, including the "very large number of corrupt
#  files" scenario where most paths must be omitted to keep the alert short.

"""

Unit tests covering the corrupt file sampling output of check_hadoop_hdfs_corrupt_files.py

Run with either:

    python3 tests/test_check_hadoop_hdfs_corrupt_files.py

or:

    pytest tests/test_check_hadoop_hdfs_corrupt_files.py

"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import importlib.util
import json
import logging
import os
import sys
import types
import unittest


# ---------------------------------------------------------------------------
# Stub out the harisekhon framework before importing the plugin under test so
# that the plugin's top-level `from harisekhon... import ...` succeeds without
# the real submodule being present.
# ---------------------------------------------------------------------------
def _install_harisekhon_stub():
    harisekhon = types.ModuleType('harisekhon')
    utils = types.ModuleType('harisekhon.utils')

    utils.log = logging.getLogger('test')

    def plural(arg):
        # mirror harisekhon.utils.plural for the integer call sites used here
        num = arg if isinstance(arg, int) else len(arg)
        return '' if num == 1 else 's'
    utils.plural = plural

    class UnknownError(Exception):
        pass
    utils.UnknownError = UnknownError

    def support_msg_api():
        return 'support msg'
    utils.support_msg_api = support_msg_api

    def validate_int(value, name, min_val=None, max_val=None):  # pylint: disable=unused-argument
        int(value)
        return True
    utils.validate_int = validate_int

    class RestNagiosPlugin(object):  # pylint: disable=too-few-public-methods
        def __init__(self, *args, **kwargs):
            self.host = 'testhost'
            self.port = 50070
            self.is_critical_called = False

        def critical(self):
            self.is_critical_called = True

    harisekhon.RestNagiosPlugin = RestNagiosPlugin
    harisekhon.utils = utils

    sys.modules['harisekhon'] = harisekhon
    sys.modules['harisekhon.utils'] = utils


def _load_plugin_module():
    _install_harisekhon_stub()
    plugin_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               '..', 'check_hadoop_hdfs_corrupt_files.py')
    spec = importlib.util.spec_from_file_location('check_hadoop_hdfs_corrupt_files', plugin_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plugin = _load_plugin_module()
CheckHadoopHDFSCorruptFiles = plugin.CheckHadoopHDFSCorruptFiles


def make_json(corrupt_paths):
    # JMX returns CorruptFiles as a JSON-encoded string holding a list of paths
    return {'beans': [{'CorruptFiles': json.dumps(corrupt_paths)}]}


class TestFormatCorruptFileSamples(unittest.TestCase):

    fmt = staticmethod(CheckHadoopHDFSCorruptFiles.format_corrupt_file_samples)

    def test_default_zero_samples_is_empty(self):
        # default keeps output short - no sample paths appended
        self.assertEqual(self.fmt(['/a', '/b', '/c'], 0), '')

    def test_empty_file_list_is_empty(self):
        self.assertEqual(self.fmt([], 5), '')

    def test_all_files_shown_no_omitted(self):
        self.assertEqual(self.fmt(['/a', '/b', '/c'], 5),
                         ' [3 sample corrupt files: /a, /b, /c]')

    def test_single_file_is_singular(self):
        self.assertEqual(self.fmt(['/a'], 5),
                         ' [1 sample corrupt file: /a]')

    def test_some_files_omitted(self):
        self.assertEqual(self.fmt(['/a', '/b', '/c', '/d'], 2),
                         ' [2 sample corrupt files: /a, /b, 2 more omitted]')

    def test_large_number_of_files_truncated(self):
        paths = ['/corrupt/{0:05d}'.format(i) for i in range(10000)]
        self.assertEqual(self.fmt(paths, 3),
                         ' [3 sample corrupt files: /corrupt/00000, /corrupt/00001, /corrupt/00002, '
                         '9997 more omitted]')


class TestParseJson(unittest.TestCase):

    def _check(self, corrupt_paths, max_samples):
        check = CheckHadoopHDFSCorruptFiles()
        check.max_samples = max_samples
        check.parse_json(make_json(corrupt_paths))
        return check

    def test_large_file_count_end_to_end(self):
        paths = ['/corrupt/{0:05d}'.format(i) for i in range(10000)]
        check = self._check(paths, 3)
        expected = ('HDFS has 10000 corrupt files'
                    ' [3 sample corrupt files: /corrupt/00000, /corrupt/00001, /corrupt/00002, '
                    '9997 more omitted]'
                    ' | hdfs_corrupt_files=10000')
        self.assertEqual(check.msg, expected)
        # CRITICAL must still be triggered when corrupt files exist
        self.assertTrue(check.is_critical_called)
        # perfdata must be preserved exactly and report the true total, not the sample size
        self.assertTrue(check.msg.endswith(' | hdfs_corrupt_files=10000'))

    def test_default_output_stays_short(self):
        # with the default (max_samples=0) the output is the count only, even with many files
        paths = ['/corrupt/{0:05d}'.format(i) for i in range(10000)]
        check = self._check(paths, 0)
        self.assertEqual(check.msg, 'HDFS has 10000 corrupt files | hdfs_corrupt_files=10000')
        self.assertNotIn('sample corrupt file', check.msg)
        self.assertTrue(check.is_critical_called)

    def test_no_corrupt_files_is_ok(self):
        check = self._check([], 5)
        self.assertEqual(check.msg, 'HDFS has 0 corrupt files | hdfs_corrupt_files=0')
        self.assertFalse(check.is_critical_called)
        self.assertNotIn('[', check.msg)

    def test_small_count_with_samples(self):
        check = self._check(['/a', '/b'], 5)
        self.assertEqual(check.msg,
                         'HDFS has 2 corrupt files [2 sample corrupt files: /a, /b] | hdfs_corrupt_files=2')
        self.assertTrue(check.is_critical_called)


if __name__ == '__main__':
    unittest.main()
