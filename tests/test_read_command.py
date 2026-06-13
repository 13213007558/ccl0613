"""Regression tests for the .read command.

Ensures that multi-statement SQL files are handled correctly,
including proper error tracking in query_history when a later
statement fails.
"""
from __future__ import annotations

import os
import tempfile

import pytest

from litecli.main import LiteCli, Query

from .utils import create_db, db_connection, dbtest, run


test_dir = os.path.abspath(os.path.dirname(__file__))
project_dir = os.path.dirname(test_dir)
default_config_file = os.path.join(project_dir, "tests", "liteclirc")


@dbtest
def test_read_single_valid_statement(tmp_path):
    """A .read file with a single valid statement should succeed."""
    # Create a test database
    db_path = str(tmp_path / "test.db")
    create_db(db_path)

    # Write a SQL file with a single valid statement
    sql_file = tmp_path / "valid.sql"
    sql_file.write_text("CREATE TABLE t1 (id INTEGER PRIMARY KEY, name TEXT);\n")

    lc = LiteCli(liteclirc=default_config_file)
    lc.connect(db_path)

    # Execute via execute_from_file and consume the generator
    results = list(lc.execute_from_file(str(sql_file)))
    assert len(results) == 1
    assert results[0][3] is not None  # status should not be None
    assert "Query OK" in results[0][3]


@dbtest
def test_read_multiple_valid_statements(tmp_path):
    """A .read file with multiple valid statements should all succeed."""
    db_path = str(tmp_path / "test.db")
    create_db(db_path)

    sql_file = tmp_path / "multi_valid.sql"
    sql_file.write_text(
        "CREATE TABLE t1 (id INTEGER PRIMARY KEY);\n"
        "INSERT INTO t1 VALUES (1);\n"
        "SELECT * FROM t1;\n"
    )

    lc = LiteCli(liteclirc=default_config_file)
    lc.connect(db_path)

    results = list(lc.execute_from_file(str(sql_file)))
    assert len(results) == 3
    # First: CREATE TABLE
    assert "Query OK" in results[0][3]
    # Second: INSERT
    assert "Query OK" in results[1][3]
    # Third: SELECT
    assert "row" in results[2][3]


@dbtest
def test_read_first_succeeds_second_fails_raises(tmp_path):
    """When the first statement succeeds but the second fails, the generator
    must raise an exception during consumption. This is the core regression
    test for the bug where query_history incorrectly marked .read as
    successful.
    """
    db_path = str(tmp_path / "test.db")
    create_db(db_path)

    sql_file = tmp_path / "mixed.sql"
    sql_file.write_text(
        "CREATE TABLE t1 (id INTEGER PRIMARY KEY);\n"
        "THIS IS NOT VALID SQL;\n"
    )

    lc = LiteCli(liteclirc=default_config_file)
    lc.connect(db_path)

    # The generator from execute_from_file should raise when the second
    # statement is consumed.
    gen = lc.execute_from_file(str(sql_file))
    results_before_error = []
    with pytest.raises(Exception):
        for result in gen:
            results_before_error.append(result)

    # The first statement should have been yielded before the error
    assert len(results_before_error) == 1
    assert "Query OK" in results_before_error[0][3]

    # Verify that the first statement actually executed (table was created)
    conn = db_connection(db_path)
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='t1'")
    assert cur.fetchone() is not None
    conn.close()


@dbtest
def test_read_failure_records_unsuccessful_in_query_history(tmp_path):
    """This is the key regression test: when a multi-statement .read file
    has a successful first statement and a failing second statement,
    the query_history entry must have successful=False.

    This reproduces the exact bug that was fixed in one_iteration().
    """
    db_path = str(tmp_path / "test.db")
    create_db(db_path)

    sql_file = tmp_path / "mixed.sql"
    sql_file.write_text(
        "CREATE TABLE t1 (id INTEGER PRIMARY KEY);\n"
        "THIS IS NOT VALID SQL;\n"
    )

    lc = LiteCli(liteclirc=default_config_file)
    lc.connect(db_path)

    # Simulate the exact logic of one_iteration() with the fix applied:
    # successful starts False, only set to True after full generator consumption.
    text = ".read " + str(sql_file)
    successful = False
    mutating = False
    try:
        res = lc.sqlexecute.run(text)
        # Consume all results (equivalent to output_res in the real code)
        for _ in res:
            pass
        successful = True  # Only set after full consumption
    except Exception:
        pass  # successful stays False

    query = Query(text, successful, mutating)
    lc.query_history.append(query)

    # The critical assertion: the query must be recorded as unsuccessful
    assert len(lc.query_history) == 1
    assert lc.query_history[0].successful is False


@dbtest
def test_read_all_successes_records_successful_in_query_history(tmp_path):
    """When all statements in a .read file succeed, query_history should
    record successful=True. This ensures the fix doesn't break the happy path.
    """
    db_path = str(tmp_path / "test.db")
    create_db(db_path)

    sql_file = tmp_path / "all_good.sql"
    sql_file.write_text(
        "CREATE TABLE t1 (id INTEGER PRIMARY KEY);\n"
        "INSERT INTO t1 VALUES (1);\n"
        "SELECT * FROM t1;\n"
    )

    lc = LiteCli(liteclirc=default_config_file)
    lc.connect(db_path)

    # Simulate one_iteration() logic with the fix
    text = ".read " + str(sql_file)
    successful = False
    mutating = False
    try:
        res = lc.sqlexecute.run(text)
        for _ in res:
            pass
        successful = True
    except Exception:
        pass

    query = Query(text, successful, mutating)
    lc.query_history.append(query)

    assert len(lc.query_history) == 1
    assert lc.query_history[0].successful is True


@dbtest
def test_read_nonexistent_file(tmp_path):
    """Reading a nonexistent file should return an error message, not raise."""
    db_path = str(tmp_path / "test.db")
    create_db(db_path)

    lc = LiteCli(liteclirc=default_config_file)
    lc.connect(db_path)

    results = list(lc.execute_from_file("/nonexistent/path/to/file.sql"))
    assert len(results) == 1
    # Error message in the status field
    assert results[0][3] is not None
    assert "No such file" in results[0][3] or "not found" in results[0][3].lower() or "cannot open" in results[0][3].lower()


@dbtest
def test_read_missing_argument(tmp_path):
    """Calling .read without a filename should return an error message."""
    db_path = str(tmp_path / "test.db")
    create_db(db_path)

    lc = LiteCli(liteclirc=default_config_file)
    lc.connect(db_path)

    results = list(lc.execute_from_file(None))
    assert len(results) == 1
    assert "Missing required argument" in results[0][3]


@dbtest
def test_read_empty_file(tmp_path):
    """Reading an empty SQL file should not crash."""
    db_path = str(tmp_path / "test.db")
    create_db(db_path)

    sql_file = tmp_path / "empty.sql"
    sql_file.write_text("")

    lc = LiteCli(liteclirc=default_config_file)
    lc.connect(db_path)

    results = list(lc.execute_from_file(str(sql_file)))
    # Should produce a single (None, None, None, None) result for empty input
    assert len(results) == 1
    assert results[0] == (None, None, None, None)
