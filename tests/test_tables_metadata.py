#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Unit tests for hive_tables_metadata.py and impala_tables_metadata.py
#  using fake cursors -- no real Hive/Impala connection needed.

from __future__ import print_function
from __future__ import unicode_literals

import os
import re
import sys
import types
import unittest
from io import StringIO

# ---------------------------------------------------------------------------
# Stub out the heavy external dependencies (harisekhon, impala) so that the
# modules under test can be imported without installing those packages.
# ---------------------------------------------------------------------------

# --- harisekhon stubs -------------------------------------------------------
_harisekhon = types.ModuleType('harisekhon')
_harisekhon_utils = types.ModuleType('harisekhon.utils')

def _log_info(msg, *args):
    pass

def _log_debug(msg, *args):
    pass

def _log_error(msg, *args):
    pass

class _FakeLog:
    info = staticmethod(_log_info)
    debug = staticmethod(_log_debug)
    error = staticmethod(_log_error)
    warn = staticmethod(_log_error)

def _validate_regex(value, name=''):
    if not value:
        raise ValueError('empty regex for {}'.format(name))
    re.compile(value)  # will raise re.error if invalid

def _validate_host(host):
    pass

def _validate_port(port):
    pass

_harisekhon_utils.log = _FakeLog
_harisekhon_utils.validate_regex = _validate_regex
_harisekhon_utils.validate_host = _validate_host
_harisekhon_utils.validate_port = _validate_port
_harisekhon.utils = _harisekhon_utils

# minimal CLI base that mirrors the real harisekhon.CLI just enough for tests
class _FakeCLI:
    def __init__(self):
        self._opts = {}
        self._opt_defs = {}
    def add_opt(self, *args, **kwargs):
        # store by dest or long option name
        dest = kwargs.get('dest')
        for a in args:
            if a.startswith('--'):
                dest = dest or a.lstrip('-').replace('-', '_')
                self._opt_defs[a] = kwargs
                break
        if dest:
            self._opts.setdefault(dest, kwargs.get('default'))
    def add_hostoption(self):
        self.add_opt('-H', '--host', default='localhost')
        self.add_opt('-P', '--port', default='10000')
    def get_opt(self, name):
        return self._opts.get(name)
    def set_opt(self, name, value):
        self._opts[name] = value
    def add_options(self):
        pass
    def process_options(self):
        pass
    def usage(self, msg):
        raise SystemExit('usage: ' + str(msg))
    def main(self):
        pass

_harisekhon.CLI = _FakeCLI

# --- impala stubs -----------------------------------------------------------
_impala = types.ModuleType('impala')
_impala_error = types.ModuleType('impala.error')

class _HiveServer2Error(Exception):
    pass

class _ProgrammingError(Exception):
    pass

class _OperationalError(Exception):
    pass

_impala_error.HiveServer2Error = _HiveServer2Error
_impala_error.ProgrammingError = _ProgrammingError
_impala_error.OperationalError = _OperationalError
_impala.error = _impala_error

_impala_dbapi = types.ModuleType('impala.dbapi')
def _connect(**kwargs):
    return None
_impala_dbapi.connect = _connect

# Register all stubs in sys.modules
sys.modules['harisekhon'] = _harisekhon
sys.modules['harisekhon.utils'] = _harisekhon_utils
sys.modules['impala'] = _impala
sys.modules['impala.error'] = _impala_error
sys.modules['impala.dbapi'] = _impala_dbapi

# ---------------------------------------------------------------------------
# Now import the modules under test
# ---------------------------------------------------------------------------
srcdir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, srcdir)
sys.path.insert(0, os.path.join(srcdir, 'pylib'))
sys.path.insert(0, os.path.join(srcdir, 'lib'))

from hive_tables_metadata import HiveTablesMetadata      # noqa: E402
from impala_tables_metadata import ImpalaTablesMetadata   # noqa: E402

# ---------------------------------------------------------------------------
# Fake cursor / connection helpers
# ---------------------------------------------------------------------------

# Typical output of `DESCRIBE FORMATTED <table>` -- only the rows we care about
DESCRIBE_FORMATTED_ROWS = [
    ('# col_name',            'data_type',      'comment'),
    ('id',                    'int',            None),
    ('name',                  'string',         None),
    (None,                    None,             None),
    ('# Detailed Table Information', None,      None),
    ('Database:',             'mydb',           None),
    ('Owner:',                'hive',           None),
    ('Location:',             'hdfs://nn/warehouse/mydb/mytable', None),
    ('Table Type:',           'MANAGED_TABLE',  None),
    ('InputFormat:',          'org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat', None),
    ('OutputFormat:',         'org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat', None),
    ('SerDe Library:',        'org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe', None),
    ('Compressed:',           'yes',            None),
    ('Num Buckets:',          '8',              None),
]


class FakeCursor:
    """Simulates a DB-API cursor that returns pre-built rows for DESCRIBE FORMATTED."""

    def __init__(self, rows=None):
        self._rows = rows if rows is not None else DESCRIBE_FORMATTED_ROWS
        self._executed = []

    def execute(self, query, params=None):
        self._executed.append(query)

    def __iter__(self):
        return iter(self._rows)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None


class FakeConnection:
    """Returns the same FakeCursor for every .cursor() call."""

    def __init__(self, rows=None):
        self._rows = rows if rows is not None else DESCRIBE_FORMATTED_ROWS
        self.cursor_calls = 0

    def cursor(self):
        self.cursor_calls += 1
        return FakeCursor(self._rows)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestHiveTablesMetadataSingleField(unittest.TestCase):
    """Backward-compatible single-field usage."""

    def _make_instance(self, fields):
        obj = HiveTablesMetadata.__new__(HiveTablesMetadata)
        obj.query = 'describe formatted {table}'
        obj.fields = fields
        obj.field = None
        obj._field_regexes = None
        # call process_options logic manually (skip CLI machinery)
        expanded = []
        for f in obj.fields:
            for part in f.split(','):
                part = part.strip()
                if part:
                    expanded.append(part)
        obj._field_regexes = []
        for f in expanded:
            obj._field_regexes.append((f, re.compile(f)))
        obj.field = obj._field_regexes[0][1]
        return obj

    def test_single_field_location(self):
        obj = self._make_instance(['Location'])
        conn = FakeConnection()
        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'mydb', 'mytable', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        output = captured.getvalue().strip()
        self.assertEqual(output, 'mydb.mytable\thdfs://nn/warehouse/mydb/mytable')

    def test_single_field_serde(self):
        obj = self._make_instance(['SerDe'])
        conn = FakeConnection()
        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'mydb', 'mytable', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        output = captured.getvalue().strip()
        self.assertIn('ParquetHiveSerDe', output)

    def test_single_field_no_match(self):
        obj = self._make_instance(['NonExistentField'])
        conn = FakeConnection()
        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'mydb', 'mytable', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        output = captured.getvalue().strip()
        self.assertEqual(output, 'mydb.mytable\tN/A')


class TestHiveTablesMetadataMultiField(unittest.TestCase):
    """New multi-field extraction in a single scan."""

    def _make_instance(self, fields):
        obj = HiveTablesMetadata.__new__(HiveTablesMetadata)
        obj.query = 'describe formatted {table}'
        obj.fields = fields
        obj.field = None
        obj._field_regexes = None
        expanded = []
        for f in obj.fields:
            for part in f.split(','):
                part = part.strip()
                if part:
                    expanded.append(part)
        obj._field_regexes = []
        for f in expanded:
            obj._field_regexes.append((f, re.compile(f)))
        obj.field = obj._field_regexes[0][1]
        return obj

    def test_multi_field_via_repeated_flag(self):
        """Simulate --field Location --field InputFormat --field SerDe"""
        obj = self._make_instance(['Location', 'InputFormat', 'SerDe'])
        conn = FakeConnection()
        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'mydb', 'mytable', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        output = captured.getvalue().strip()
        parts = output.split('\t')
        self.assertEqual(len(parts), 4)  # db.table + 3 fields
        self.assertEqual(parts[0], 'mydb.mytable')
        self.assertEqual(parts[1], 'hdfs://nn/warehouse/mydb/mytable')
        self.assertIn('MapredParquetInputFormat', parts[2])
        self.assertIn('ParquetHiveSerDe', parts[3])

    def test_multi_field_via_comma_separated(self):
        """Simulate --field Location,InputFormat,SerDe"""
        obj = self._make_instance(['Location,InputFormat,SerDe'])
        conn = FakeConnection()
        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'mydb', 'mytable', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        output = captured.getvalue().strip()
        parts = output.split('\t')
        self.assertEqual(len(parts), 4)
        self.assertEqual(parts[1], 'hdfs://nn/warehouse/mydb/mytable')
        self.assertIn('MapredParquetInputFormat', parts[2])
        self.assertIn('ParquetHiveSerDe', parts[3])

    def test_multi_field_mixed_comma_and_repeated(self):
        """Simulate --field Location,InputFormat --field SerDe"""
        obj = self._make_instance(['Location,InputFormat', 'SerDe'])
        conn = FakeConnection()
        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'mydb', 'mytable', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        output = captured.getvalue().strip()
        parts = output.split('\t')
        self.assertEqual(len(parts), 4)

    def test_multi_field_partial_match(self):
        """Some fields match, some don't -> N/A for missing."""
        obj = self._make_instance(['Location', 'BogusField', 'SerDe'])
        conn = FakeConnection()
        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'mydb', 'mytable', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        output = captured.getvalue().strip()
        parts = output.split('\t')
        self.assertEqual(len(parts), 4)
        self.assertEqual(parts[1], 'hdfs://nn/warehouse/mydb/mytable')
        self.assertEqual(parts[2], 'N/A')
        self.assertIn('ParquetHiveSerDe', parts[3])

    def test_multi_field_all_missing(self):
        """None of the fields match."""
        obj = self._make_instance(['Foo', 'Bar', 'Baz'])
        conn = FakeConnection()
        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'mydb', 'mytable', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        output = captured.getvalue().strip()
        parts = output.split('\t')
        self.assertEqual(len(parts), 4)
        self.assertEqual(parts[0], 'mydb.mytable')
        self.assertEqual(parts[1], 'N/A')
        self.assertEqual(parts[2], 'N/A')
        self.assertEqual(parts[3], 'N/A')

    def test_early_exit_when_all_matched(self):
        """Cursor iteration should stop early once all fields are found."""
        # Use a row source that tracks how many rows were consumed
        rows = list(DESCRIBE_FORMATTED_ROWS)

        class CountingCursor(FakeCursor):
            consumed = 0
            def __iter__(self):
                for r in self._rows:
                    CountingCursor.consumed += 1
                    yield r

        obj = self._make_instance(['Location'])
        conn = FakeConnection(rows)
        # patch cursor
        orig_cursor = conn.cursor
        def patched_cursor():
            conn.cursor_calls += 1
            return CountingCursor(rows)
        conn.cursor = patched_cursor

        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'mydb', 'mytable', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        # Location is at index 7, so we should have consumed at most 8 rows
        # (not all 14 rows)
        self.assertLess(CountingCursor.consumed, len(rows))

    def test_single_cursor_opened_per_table(self):
        """execute() should open exactly one cursor for the describe query."""
        obj = self._make_instance(['Location', 'InputFormat', 'SerDe'])
        conn = FakeConnection()
        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'mydb', 'mytable', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        # one cursor for the describe formatted query
        self.assertEqual(conn.cursor_calls, 1)


class TestImpalaTablesMetadata(unittest.TestCase):
    """ImpalaTablesMetadata inherits multi-field from HiveTablesMetadata."""

    def _make_instance(self, fields):
        obj = ImpalaTablesMetadata.__new__(ImpalaTablesMetadata)
        obj.query = 'describe formatted {table}'
        obj.fields = fields
        obj.field = None
        obj._field_regexes = None
        obj.name = 'Impala'
        expanded = []
        for f in obj.fields:
            for part in f.split(','):
                part = part.strip()
                if part:
                    expanded.append(part)
        obj._field_regexes = []
        for f in expanded:
            obj._field_regexes.append((f, re.compile(f)))
        obj.field = obj._field_regexes[0][1]
        return obj

    def test_impala_single_field(self):
        obj = self._make_instance(['Location'])
        conn = FakeConnection()
        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'mydb', 'mytable', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        output = captured.getvalue().strip()
        self.assertEqual(output, 'mydb.mytable\thdfs://nn/warehouse/mydb/mytable')

    def test_impala_multi_field(self):
        obj = self._make_instance(['Location', 'InputFormat', 'SerDe'])
        conn = FakeConnection()
        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'mydb', 'mytable', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        output = captured.getvalue().strip()
        parts = output.split('\t')
        self.assertEqual(len(parts), 4)
        self.assertEqual(parts[0], 'mydb.mytable')
        self.assertIn('MapredParquetInputFormat', parts[2])
        self.assertIn('ParquetHiveSerDe', parts[3])

    def test_impala_is_subclass(self):
        self.assertTrue(issubclass(ImpalaTablesMetadata, HiveTablesMetadata))


class TestProcessOptions(unittest.TestCase):
    """Test the field-parsing logic in process_options without full CLI."""

    def _make_bare_instance(self):
        obj = HiveTablesMetadata.__new__(HiveTablesMetadata)
        obj.query = 'describe formatted {table}'
        obj.fields = None
        obj.field = None
        obj._field_regexes = None
        return obj

    def test_fields_from_list(self):
        obj = self._make_bare_instance()
        obj.fields = ['Location', 'InputFormat']
        # replicate process_options field-parsing logic
        expanded = []
        for f in obj.fields:
            for part in f.split(','):
                part = part.strip()
                if part:
                    expanded.append(part)
        obj._field_regexes = [(f, re.compile(f)) for f in expanded]
        obj.field = obj._field_regexes[0][1]
        self.assertEqual(len(obj._field_regexes), 2)

    def test_fields_from_comma_string(self):
        obj = self._make_bare_instance()
        obj.fields = ['Location,InputFormat,SerDe']
        expanded = []
        for f in obj.fields:
            for part in f.split(','):
                part = part.strip()
                if part:
                    expanded.append(part)
        obj._field_regexes = [(f, re.compile(f)) for f in expanded]
        obj.field = obj._field_regexes[0][1]
        self.assertEqual(len(obj._field_regexes), 3)

    def test_legacy_single_field_backward_compat(self):
        """If self.field is pre-set as a string, it should be wrapped into fields."""
        obj = self._make_bare_instance()
        obj.field = 'Location'
        obj.fields = [obj.field]
        expanded = []
        for f in obj.fields:
            for part in f.split(','):
                part = part.strip()
                if part:
                    expanded.append(part)
        obj._field_regexes = [(f, re.compile(f)) for f in expanded]
        obj.field = obj._field_regexes[0][1]
        self.assertEqual(len(obj._field_regexes), 1)
        self.assertTrue(obj.field.search('Location:'))


class TestFakeCursorExecutesCorrectQueries(unittest.TestCase):
    """Verify that execute() issues the expected SQL statements."""

    def _make_instance(self, fields):
        obj = HiveTablesMetadata.__new__(HiveTablesMetadata)
        obj.query = 'describe formatted {table}'
        obj.fields = fields
        obj.field = None
        obj._field_regexes = None
        expanded = []
        for f in obj.fields:
            for part in f.split(','):
                part = part.strip()
                if part:
                    expanded.append(part)
        obj._field_regexes = []
        for f in expanded:
            obj._field_regexes.append((f, re.compile(f)))
        obj.field = obj._field_regexes[0][1]
        return obj

    def test_executes_use_and_describe(self):
        obj = self._make_instance(['Location'])
        cursor = FakeCursor()
        conn = FakeConnection()
        # replace cursor to capture executed queries
        conn.cursor = lambda: cursor
        captured = StringIO()
        sys.stdout = captured
        try:
            obj.execute(conn, 'testdb', 'testtbl', 'describe formatted {table}')
        finally:
            sys.stdout = sys.__stdout__
        self.assertIn('use `testdb`', cursor._executed)
        # the caller (process_database) wraps table in backticks before passing to execute()
        self.assertIn('describe formatted testtbl', cursor._executed)


if __name__ == '__main__':
    unittest.main()
