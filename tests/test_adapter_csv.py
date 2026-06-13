#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Unit tests for adapter_csv.py CSV quoting / delimiter handling
#
#  https://github.com/HariSekhon/Nagios-Plugins
#
#  License: see accompanying Hari Sekhon LICENSE file
#

"""

Tests that adapter_csv.py emits standards-compliant (RFC-4180-style) CSV:

  - fields containing the separator, double quotes or newlines are properly quoted
  - plain fields stay unquoted (backwards compatible with the existing tests)
  - the field separator is configurable

These tests import adapter_csv directly, which requires the bundled 'pylib'
(harisekhon) submodule. If that submodule is not checked out the whole test
case is skipped rather than failing.

"""

from __future__ import absolute_import
from __future__ import print_function

import csv
import io
import os
import re
import sys
import unittest
from contextlib import redirect_stdout

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

try:
    from adapter_csv import AdapterCSV
    _SKIP_REASON = None
except SystemExit:
    # adapter_csv calls sys.exit(4) if the harisekhon pylib submodule is missing
    AdapterCSV = None
    _SKIP_REASON = 'harisekhon pylib submodule not available (adapter_csv exited on import)'
except ImportError as _exc:  # pragma: no cover - environment dependent
    AdapterCSV = None
    _SKIP_REASON = 'unable to import adapter_csv: {0}'.format(_exc)


@unittest.skipUnless(AdapterCSV is not None, _SKIP_REASON or 'adapter_csv unavailable')
class AdapterCSVTest(unittest.TestCase):

    # mirrors AdapterCSV.__init__'s perfdata_regex (we build instances without
    # __init__ to avoid pulling in the full CLI/argparse machinery)
    PERFDATA_REGEX = re.compile(r'(\d+(?:\.\d+)?)([A-Za-z]{1,2}|%)?')

    def _adapter(self, message='', separator=',', no_header=True, status='OK'):
        adapter = AdapterCSV.__new__(AdapterCSV)
        adapter._status = status
        adapter.message = message
        adapter.perfdata = []
        adapter.headers = ['STATUS', 'MESSAGE']
        adapter.separator = separator
        adapter.perfdata_regex = self.PERFDATA_REGEX
        opts = {'no_header': no_header, 'separator': None}
        adapter.get_opt = lambda name: opts.get(name)
        return adapter

    def _output(self, adapter):
        buf = io.StringIO()
        with redirect_stdout(buf):
            adapter.output()
        return buf.getvalue()

    # ---- format_row: proper quoting ---------------------------------------

    def test_format_row_plain_is_unquoted(self):
        # backwards compatible with the existing shell tests
        self.assertEqual(
            AdapterCSV.format_row(['OK', 'test message', '10', '5', '1001']),
            'OK,test message,10,5,1001\n')

    def test_format_row_quotes_comma(self):
        self.assertEqual(AdapterCSV.format_row(['OK', 'a,b', '10']), 'OK,"a,b",10\n')

    def test_format_row_escapes_embedded_double_quotes(self):
        self.assertEqual(
            AdapterCSV.format_row(['OK', 'he said "x"', '5']),
            'OK,"he said ""x""",5\n')

    def test_format_row_quotes_newline(self):
        self.assertEqual(AdapterCSV.format_row(['OK', 'line1\nline2']), 'OK,"line1\nline2"\n')

    def test_format_row_custom_delimiter_leaves_comma_bare(self):
        self.assertEqual(AdapterCSV.format_row(['OK', 'a,b'], ';'), 'OK;a,b\n')

    def test_format_row_custom_delimiter_quotes_that_delimiter(self):
        self.assertEqual(AdapterCSV.format_row(['OK', 'a;b'], ';'), 'OK;"a;b"\n')

    def test_format_row_tab_delimiter(self):
        self.assertEqual(AdapterCSV.format_row(['OK', 'a,b', '1'], '\t'), 'OK\ta,b\t1\n')

    # ---- process_message: special chars are preserved, not mangled --------

    def test_process_message_preserves_comma_and_newline(self):
        adapter = self._adapter(message='OK: value 1,000\nline2')
        adapter.process_message()
        self.assertEqual(adapter.message, 'value 1,000\nline2')

    def test_process_message_normalizes_crlf(self):
        adapter = self._adapter(message='line1\r\nline2\r\n')
        adapter.process_message()
        self.assertEqual(adapter.message, 'line1\nline2')

    # ---- process_perfdata -------------------------------------------------

    def test_process_perfdata_extracts_values_and_headers(self):
        adapter = self._adapter(message='msg | perf1=10s;1;2 perf2=5%;80;90;0;100 perf3=1001')
        adapter.process_perfdata()
        self.assertEqual(adapter.perfdata, ['10', '5', '1001'])
        self.assertEqual(adapter.headers,
                         ['STATUS', 'MESSAGE', 'PERF1 (S)', 'PERF2 (%)', 'PERF3'])
        self.assertEqual(adapter.message, 'msg')

    # ---- output(): end to end --------------------------------------------

    def test_output_quotes_comma_quote_newline_with_perfdata(self):
        adapter = self._adapter(no_header=False)
        adapter.message = 'value 1,000 and he said "hi"\nsecond line'
        adapter.perfdata = ['10']
        adapter.headers = ['STATUS', 'MESSAGE', 'SIZE (MB)']
        expected = ('STATUS,MESSAGE,SIZE (MB)\n'
                    'OK,"value 1,000 and he said ""hi""\nsecond line",10\n')
        self.assertEqual(self._output(adapter), expected)

    def test_output_no_header(self):
        adapter = self._adapter(message='plain', no_header=True)
        self.assertEqual(self._output(adapter), 'OK,plain\n')

    def test_output_round_trips_through_csv_reader(self):
        # the real goal: a downstream CSV parser recovers the exact fields
        adapter = self._adapter(no_header=True)
        adapter.message = 'comma, "quote" and\nnewline'
        adapter.perfdata = ['42']
        rows = list(csv.reader(io.StringIO(self._output(adapter))))
        self.assertEqual(rows, [['OK', 'comma, "quote" and\nnewline', '42']])

    def test_output_custom_delimiter_round_trips(self):
        adapter = self._adapter(no_header=True, separator=';')
        adapter.message = 'has;semicolon and a,comma'
        adapter.perfdata = ['7']
        out = self._output(adapter)
        rows = list(csv.reader(io.StringIO(out), delimiter=';'))
        self.assertEqual(rows, [['OK', 'has;semicolon and a,comma', '7']])


if __name__ == '__main__':
    unittest.main()
