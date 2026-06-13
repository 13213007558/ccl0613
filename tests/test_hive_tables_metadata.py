#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Unit tests for hive_tables_metadata.py / impala_tables_metadata.py
#
#  These tests exercise the real HiveTablesMetadata.execute() field extraction
#  against a fake DB-API cursor, so they need no running Hive/Impala and no
#  network access. The heavyweight 'harisekhon' pylib submodule and the 'impala'
#  (impyla) package are not required to test the field logic, so just enough of
#  them is stubbed in sys.modules to allow the tools to import.
#

from __future__ import absolute_import
from __future__ import print_function

import os
import re
import sys
import types
import unittest
from contextlib import redirect_stdout
from io import StringIO

srcdir = os.path.abspath(os.path.dirname(__file__))
rootdir = os.path.dirname(srcdir)
# import the tools under test from the repo root
sys.path.insert(0, rootdir)


def install_stub_dependencies():
    # Use setdefault so that if the real packages happen to be installed they win
    # and these stubs are simply ignored.

    # --- impala / impyla ---
    impala_mod = types.ModuleType('impala')
    impala_dbapi = types.ModuleType('impala.dbapi')
    impala_dbapi.connect = lambda *args, **kwargs: None
    impala_error = types.ModuleType('impala.error')
    for exc_name in ('HiveServer2Error', 'OperationalError', 'ProgrammingError'):
        setattr(impala_error, exc_name, type(exc_name, (Exception,), {}))
    impala_mod.dbapi = impala_dbapi
    impala_mod.error = impala_error
    sys.modules.setdefault('impala', impala_mod)
    sys.modules.setdefault('impala.dbapi', impala_dbapi)
    sys.modules.setdefault('impala.error', impala_error)

    # --- harisekhon pylib ---
    class StubLog(object):
        def info(self, *args, **kwargs):
            pass

        def debug(self, *args, **kwargs):
            pass

        def error(self, *args, **kwargs):
            pass

        def setLevel(self, *args, **kwargs):
            pass

    def validate_regex(regex, name='', **kwargs):  # pylint: disable=unused-argument
        # mirror the real helper closely enough for tests: reject invalid regexes
        if regex is None:
            raise AssertionError('{} regex not defined'.format(name))
        re.compile(regex)
        return True

    def noop_validate(*args, **kwargs):  # pylint: disable=unused-argument
        return True

    class StubCLI(object):
        # the tools only ever chain super().__init__(); nothing else is touched
        # during the code paths these tests cover
        def __init__(self, *args, **kwargs):
            pass

    harisekhon_mod = types.ModuleType('harisekhon')
    harisekhon_mod.CLI = StubCLI
    harisekhon_utils = types.ModuleType('harisekhon.utils')
    harisekhon_utils.log = StubLog()
    harisekhon_utils.validate_regex = validate_regex
    harisekhon_utils.validate_host = noop_validate
    harisekhon_utils.validate_port = noop_validate
    harisekhon_mod.utils = harisekhon_utils
    sys.modules.setdefault('harisekhon', harisekhon_mod)
    sys.modules.setdefault('harisekhon.utils', harisekhon_utils)


install_stub_dependencies()

# pylint: disable=wrong-import-position
from hive_tables_metadata import HiveTablesMetadata
from impala_tables_metadata import ImpalaTablesMetadata


# realistic 'describe formatted <table>' output (col_name, data_type, comment)
LOCATION = 'hdfs://nn/warehouse/mydb.db/mytable'
INPUTFORMAT = 'org.apache.hadoop.mapred.TextInputFormat'
OUTPUTFORMAT = 'org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat'
SERDE = 'org.apache.hadoop.hive.serde2.lazy.LazySimpleSerDe'

DESCRIBE_FORMATTED_ROWS = [
    ('# col_name', 'data_type', 'comment'),
    ('id', 'int', ''),
    ('name', 'string', ''),
    ('', None, None),
    ('# Detailed Table Information', None, None),
    ('Database:', 'mydb', ''),
    ('Owner:', 'hari', ''),
    ('Location:', LOCATION, ''),
    ('Table Type:', 'MANAGED_TABLE', ''),
    ('', None, None),
    ('# Storage Information', None, None),
    ('SerDe Library:', SERDE, None),
    ('InputFormat:', INPUTFORMAT, None),
    ('OutputFormat:', OUTPUTFORMAT, None),
]


class FakeCursor(object):

    def __init__(self, rows):
        self._rows = rows
        self.statements = []

    def execute(self, statement, *args, **kwargs):  # pylint: disable=unused-argument
        self.statements.append(statement)

    def __iter__(self):
        return iter(self._rows)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


class FakeConnection(object):

    def __init__(self, rows):
        self._rows = rows
        self.cursors = []

    def cursor(self):
        cursor = FakeCursor(self._rows)
        self.cursors.append(cursor)
        return cursor


class HiveTablesMetadataExecuteTest(unittest.TestCase):

    cls = HiveTablesMetadata

    def run_execute(self, fields, rows=None, database='mydb', table='mytable'):
        if rows is None:
            rows = DESCRIBE_FORMATTED_ROWS
        instance = self.cls()
        # this is exactly the state process_options() leaves self.field in
        instance.field = self.cls._compile_fields(fields)
        conn = FakeConnection(rows)
        buf = StringIO()
        with redirect_stdout(buf):
            instance.execute(conn, database, table, 'describe formatted {table}')
        return buf.getvalue().strip(), conn

    def test_single_field_is_backward_compatible(self):
        output, _ = self.run_execute(['Location'])
        self.assertEqual(output, 'mydb.mytable\t{}'.format(LOCATION))
        # single field must not introduce extra tab separated columns
        self.assertEqual(output.count('\t'), 1)

    def test_multiple_fields_in_one_pass(self):
        output, _ = self.run_execute(['Location', 'InputFormat', 'SerDe'])
        expected = 'mydb.mytable\t' + '\t'.join([LOCATION, INPUTFORMAT, SERDE])
        self.assertEqual(output, expected)

    def test_multiple_fields_keep_requested_order(self):
        output, _ = self.run_execute(['SerDe', 'Location'])
        expected = 'mydb.mytable\t' + '\t'.join([SERDE, LOCATION])
        self.assertEqual(output, expected)

    def test_unmatched_field_returns_na(self):
        output, _ = self.run_execute(['NoSuchField'])
        self.assertEqual(output, 'mydb.mytable\tN/A')

    def test_mixed_matched_and_unmatched_fields(self):
        output, _ = self.run_execute(['Location', 'NoSuchField', 'SerDe'])
        expected = 'mydb.mytable\t' + '\t'.join([LOCATION, 'N/A', SERDE])
        self.assertEqual(output, expected)

    def test_first_matching_row_wins(self):
        rows = [
            ('Location:', 'first', ''),
            ('Location:', 'second', ''),
        ]
        output, _ = self.run_execute(['Location'], rows=rows)
        self.assertEqual(output, 'mydb.mytable\tfirst')

    def test_use_and_describe_statements_executed(self):
        _, conn = self.run_execute(['Location'])
        # execute() opens a single cursor and runs 'use' then the describe query
        self.assertEqual(len(conn.cursors), 1)
        self.assertEqual(
            conn.cursors[0].statements,
            ['use `mydb`', 'describe formatted mytable'],
        )


class ImpalaTablesMetadataExecuteTest(HiveTablesMetadataExecuteTest):

    # re-run the whole suite through the Impala entry point to prove it shares
    # the multi-field code path
    cls = ImpalaTablesMetadata

    def test_impala_inherits_hive_execute(self):
        self.assertTrue(issubclass(ImpalaTablesMetadata, HiveTablesMetadata))
        self.assertIs(ImpalaTablesMetadata.execute, HiveTablesMetadata.execute)


class CompileFieldsTest(unittest.TestCase):

    def test_single_string_becomes_one_regex(self):
        compiled = HiveTablesMetadata._compile_fields('Location')
        self.assertEqual(len(compiled), 1)
        self.assertTrue(compiled[0].search('Location:'))

    def test_list_compiles_each_field(self):
        compiled = HiveTablesMetadata._compile_fields(['Location', 'SerDe'])
        self.assertEqual(len(compiled), 2)
        for regex in compiled:
            self.assertTrue(hasattr(regex, 'search'))

    def test_invalid_regex_is_rejected(self):
        with self.assertRaises(Exception):
            HiveTablesMetadata._compile_fields(['['])


if __name__ == '__main__':
    unittest.main()
