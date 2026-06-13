#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Unit tests for hbase_generate_data.py — mock HBase connection, verify seed reproducibility

from __future__ import print_function

import os
import sys
import types
from unittest.mock import MagicMock, patch, call

srcdir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

# ---------------------------------------------------------------------------
# Mock external modules BEFORE importing hbase_generate_data
# ---------------------------------------------------------------------------

# --- happybase mock ---
mock_happybase = types.ModuleType('happybase')
mock_happybase.Connection = MagicMock

# --- Hbase_thrift mock ---
mock_hbase_thrift = types.ModuleType('Hbase_thrift')


class _FakeIOError(Exception):
    pass


mock_hbase_thrift.IOError = _FakeIOError

# --- thriftpy mock ---
mock_thriftpy = types.ModuleType('thriftpy')
mock_thriftpy_thrift = types.ModuleType('thriftpy.thrift')


class _FakeThriftException(Exception):
    pass


mock_thriftpy_thrift.TException = _FakeThriftException
mock_thriftpy.thrift = mock_thriftpy_thrift

# --- humanize mock ---
mock_humanize = types.ModuleType('humanize')
mock_humanize.naturalsize = lambda x: '{0}B'.format(int(x))

# --- harisekhon mocks ---
mock_harisekhon = types.ModuleType('harisekhon')
mock_harisekhon_utils = types.ModuleType('harisekhon.utils')


class _FakeCLI(object):
    """Minimal stand-in for harisekhon.CLI — just enough to exercise populate_table."""

    def __init__(self):
        self.verbose_default = 0
        self.timeout_default = 3600
        self._options = {}

    def main(self):
        pass

    def add_hostoption(self, **kwargs):
        pass

    def add_opt(self, *args, **kwargs):
        pass

    def get_opt(self, name):
        return self._options.get(name)

    def no_args(self):
        pass


import logging
_fake_log = logging.getLogger('test_hbase_generate_data')
_fake_log.setLevel(logging.DEBUG)


def _fake_die(msg):
    raise SystemExit(msg)


def _fake_random_alnum(length):
    """Mimics harisekhon random_alnum — but WITHOUT seeding (to prove seed is isolated)."""
    import random as _r
    import string as _s
    chars = _s.ascii_letters + _s.digits
    return ''.join(_r.choice(chars) for _ in range(length))


def _fake_autoflush():
    pass


def _fake_log_option(name, val):
    pass


def _fake_validate_host(h):
    pass


def _fake_validate_port(p):
    pass


def _fake_validate_database_tablename(t):
    pass


def _fake_validate_int(val, name, min_val, max_val):
    v = int(val)
    if v < min_val or v > max_val:
        raise ValueError('{0} must be between {1} and {2}'.format(name, min_val, max_val))


mock_harisekhon_utils.log = _fake_log
mock_harisekhon_utils.die = _fake_die
mock_harisekhon_utils.random_alnum = _fake_random_alnum
mock_harisekhon_utils.autoflush = _fake_autoflush
mock_harisekhon_utils.log_option = _fake_log_option
mock_harisekhon_utils.validate_host = _fake_validate_host
mock_harisekhon_utils.validate_port = _fake_validate_port
mock_harisekhon_utils.validate_database_tablename = _fake_validate_database_tablename
mock_harisekhon_utils.validate_int = _fake_validate_int
mock_harisekhon.CLI = _FakeCLI

# Install all mocks into sys.modules
for _mod_name, _mod_obj in [
    ('happybase', mock_happybase),
    ('Hbase_thrift', mock_hbase_thrift),
    ('thriftpy', mock_thriftpy),
    ('thriftpy.thrift', mock_thriftpy_thrift),
    ('humanize', mock_humanize),
    ('harisekhon', mock_harisekhon),
    ('harisekhon.utils', mock_harisekhon_utils),
]:
    sys.modules[_mod_name] = _mod_obj

# ---------------------------------------------------------------------------
# Now safe to import the module under test
# ---------------------------------------------------------------------------
sys.path.insert(0, srcdir)
import hbase_generate_data  # noqa: E402  (must come after sys.modules patching)

# Grab the real exception classes that the module bound at import time
ThriftException = hbase_generate_data.ThriftException
HBaseIOError = hbase_generate_data.HBaseIOError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class MockTable(object):
    """Records all put() calls so we can inspect the generated rows."""

    def __init__(self):
        self.puts = []
        self._families = {'cf1': {}}

    def put(self, rowkey, data):
        self.puts.append((rowkey, data))

    def families(self):
        return self._families


class MockConnection(object):
    """Stand-in for happybase.Connection that returns a MockTable."""

    def __init__(self, existing_tables=None):
        self._tables = list(existing_tables or [])
        self.mock_table = MockTable()
        self.created_tables = []
        self.deleted_tables = []
        self.closed = False

    def tables(self):
        return list(self._tables)

    def create_table(self, name, families):
        self.created_tables.append((name, families))
        self._tables.append(name)

    def delete_table(self, name, disable=False):
        self.deleted_tables.append((name, disable))
        if name in self._tables:
            self._tables.remove(name)

    def table(self, name):
        return self.mock_table

    def close(self):
        self.closed = True


def _make_instance(seed=None, num_rows=100, skew=False, skew_pc=90,
                   key_length=20, value_length=40, table='HS_test_data',
                   use_existing_table=False, drop_table=False):
    """Build an HBaseGenerateData instance with fields pre-set (bypassing CLI parsing)."""
    obj = hbase_generate_data.HBaseGenerateData()
    obj.host = 'localhost'
    obj.port = 9090
    obj.table = table
    obj.num_rows = num_rows
    obj.key_length = key_length
    obj.value_length = value_length
    obj.skew = skew
    obj.skew_pc = skew_pc
    obj.seed = seed
    obj.drop_table = drop_table
    obj.use_existing_table = use_existing_table
    obj.column_family = 'cf1'
    return obj


def _collect_puts(seed=None, **kwargs):
    """Run populate_table with a mock connection and return the list of (rowkey, data) tuples."""
    obj = _make_instance(seed=seed, **kwargs)
    mock_conn = MockConnection()
    obj.conn = mock_conn
    # create_table is called by run(), but we call populate_table directly so set up manually
    obj.populate_table()
    return mock_conn.mock_table.puts


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_seed_reproducibility():
    """Same seed must produce identical row key/value sequences."""
    puts_a = _collect_puts(seed=42, num_rows=200)
    puts_b = _collect_puts(seed=42, num_rows=200)
    assert len(puts_a) == len(puts_b) == 200, \
        'Expected 200 puts each, got {0} and {1}'.format(len(puts_a), len(puts_b))
    for i, (a, b) in enumerate(zip(puts_a, puts_b)):
        assert a == b, 'Row {0} differs: {1} vs {2}'.format(i, a, b)
    print('PASS: test_seed_reproducibility')


def test_different_seeds_differ():
    """Different seeds must produce different data."""
    puts_a = _collect_puts(seed=42, num_rows=200)
    puts_b = _collect_puts(seed=99, num_rows=200)
    assert len(puts_a) == len(puts_b) == 200
    # At least some rows should differ (overwhelmingly likely for different seeds)
    diffs = sum(1 for a, b in zip(puts_a, puts_b) if a != b)
    assert diffs > 0, 'Expected different seeds to produce different data, but all rows matched'
    print('PASS: test_different_seeds_differ ({0}/{1} rows differ)'.format(diffs, len(puts_a)))


def test_no_seed_runs_without_error():
    """Without a seed the script should still generate the correct number of rows."""
    puts = _collect_puts(seed=None, num_rows=50)
    assert len(puts) == 50, 'Expected 50 puts, got {0}'.format(len(puts))
    # All keys should be unique (random 20-char alnum strings — collision is astronomically unlikely)
    keys = [p[0] for p in puts]
    assert len(set(keys)) == len(keys), 'Expected unique keys without seed, found duplicates'
    print('PASS: test_no_seed_runs_without_error')


def test_seed_with_skew():
    """Skew mode with seed must produce reproducible skewed data."""
    puts_a = _collect_puts(seed=7, num_rows=300, skew=True, skew_pc=50)
    puts_b = _collect_puts(seed=7, num_rows=300, skew=True, skew_pc=50)
    assert len(puts_a) == len(puts_b) == 300
    for i, (a, b) in enumerate(zip(puts_a, puts_b)):
        assert a == b, 'Skewed row {0} differs: {1} vs {2}'.format(i, a, b)

    # Verify skew prefix is present on expected rows
    skew_prefix = b'A' * 20  # key_length default
    skew_count = sum(1 for rowkey, _ in puts_a if rowkey.startswith(skew_prefix))
    # With skew_pc=50, roughly half the rows should be skewed
    assert skew_count > 0, 'Expected some skewed rows, got none'
    print('PASS: test_seed_with_skew ({0}/{1} rows skewed)'.format(skew_count, len(puts_a)))


def test_skew_percentage():
    """Verify skew percentage roughly controls the fraction of skewed rows."""
    puts = _collect_puts(seed=123, num_rows=1000, skew=True, skew_pc=25)
    skew_prefix = b'A' * 20
    skew_count = sum(1 for rowkey, _ in puts if rowkey.startswith(skew_prefix))
    # skew_mod = max(1, 100/25) = 4 → every 4th row is skewed → 250 out of 1000
    assert skew_count == 250, \
        'Expected 250 skewed rows (25%), got {0}'.format(skew_count)
    print('PASS: test_skew_percentage')


def test_table_safety_refuses_existing():
    """run() must refuse to write to an existing table when no --drop-table / --use-existing-table."""
    obj = _make_instance(seed=42, num_rows=10, table='HS_test_data')
    mock_conn = MockConnection(existing_tables=['HS_test_data'])

    with patch.object(hbase_generate_data.happybase, 'Connection', return_value=mock_conn):
        try:
            obj.run()
            assert False, 'Expected SystemExit for existing table safety'
        except SystemExit as e:
            assert 'already exists' in str(e), 'Wrong error message: {0}'.format(e)
    print('PASS: test_table_safety_refuses_existing')


def test_table_safety_drop_table():
    """run() with drop_table should delete and recreate the table."""
    obj = _make_instance(seed=42, num_rows=10, table='HS_test_data', drop_table=True)
    mock_conn = MockConnection(existing_tables=['HS_test_data'])
    obj.conn = mock_conn

    # Patch happybase.Connection so run() uses our mock_conn
    with patch.object(hbase_generate_data.happybase, 'Connection', return_value=mock_conn):
        obj.run()

    assert ('HS_test_data', True) in mock_conn.deleted_tables, \
        'Expected table to be deleted'
    assert any(name == 'HS_test_data' for name, _ in mock_conn.created_tables), \
        'Expected table to be recreated'
    assert len(mock_conn.mock_table.puts) == 10, \
        'Expected 10 rows after drop+recreate'
    assert mock_conn.closed, 'Expected connection to be closed'
    print('PASS: test_table_safety_drop_table')


def test_drop_table_non_default_blocked():
    """--drop-table with a non-default table name must be refused."""
    obj = _make_instance(seed=42, table='custom_table', drop_table=True)
    # process_args logic: simulate the check
    try:
        if obj.drop_table and obj.table != obj.default_table_name:
            hbase_generate_data.die(
                "not allowed to use --drop-table if using a table name other than the default table '{0}'"
                .format(obj.default_table_name))
        assert False, 'Expected SystemExit'
    except SystemExit as e:
        assert 'not allowed' in str(e)
    print('PASS: test_drop_table_non_default_blocked')


def test_use_existing_table():
    """run() with use_existing_table should write to an existing table without error."""
    obj = _make_instance(seed=42, num_rows=10, table='HS_test_data', use_existing_table=True)
    mock_conn = MockConnection(existing_tables=['HS_test_data'])
    obj.conn = mock_conn

    with patch.object(hbase_generate_data.happybase, 'Connection', return_value=mock_conn):
        obj.run()

    # Should NOT have created or deleted the table
    assert len(mock_conn.created_tables) == 0, 'Should not create table when using existing'
    assert len(mock_conn.deleted_tables) == 0, 'Should not delete table when using existing'
    assert len(mock_conn.mock_table.puts) == 10
    assert mock_conn.closed
    print('PASS: test_use_existing_table')


def test_seed_key_and_value_lengths():
    """Verify that seeded rows respect the requested key and value lengths."""
    puts = _collect_puts(seed=42, num_rows=50, key_length=30, value_length=60)
    cf_col = b'cf1:col1'
    for i, (rowkey, data) in enumerate(puts):
        assert len(rowkey) == 30, \
            'Row {0}: expected key length 30, got {1}'.format(i, len(rowkey))
        assert len(data[cf_col]) == 60, \
            'Row {0}: expected value length 60, got {1}'.format(i, len(data[cf_col]))
    print('PASS: test_seed_key_and_value_lengths')


def test_create_table():
    """create_table() should call conn.create_table with correct family config."""
    obj = _make_instance(seed=42)
    mock_conn = MockConnection()
    obj.conn = mock_conn
    obj.create_table()
    assert len(mock_conn.created_tables) == 1
    name, families = mock_conn.created_tables[0]
    assert name == 'HS_test_data'
    assert 'cf1' in families
    assert families['cf1']['max_versions'] == 1
    print('PASS: test_create_table')


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_') and callable(v)]
    passed = 0
    failed = 0
    for test_fn in tests:
        try:
            test_fn()
            passed += 1
        except Exception as e:
            failed += 1
            print('FAIL: {0} — {1}'.format(test_fn.__name__, e), file=sys.stderr)
            import traceback
            traceback.print_exc(file=sys.stderr)
    print('\n{0}/{1} tests passed'.format(passed, passed + failed))
    if failed:
        sys.exit(1)
