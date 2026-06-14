# -*- coding: utf-8 -*-
"""Tests for ATTACH DATABASE metadata refresh and auto-completion.

Covers:
- Data layer: executor.databases(), tables(), table_columns() with attached DBs
- Completer: schema-qualified table and column suggestions
- Edge case: same table name in main and aux databases
- Refresh trigger: need_completion_refresh recognizes ATTACH/DETACH
"""

from __future__ import unicode_literals

import os
import tempfile

import pytest
from prompt_toolkit.completion import Completion
from prompt_toolkit.document import Document
from unittest.mock import Mock

from litecli.main import need_completion_refresh
from litecli.sqlcompleter import SQLCompleter
from litecli.sqlexecute import SQLExecute

from .utils import create_db, db_connection, dbtest, run


# ---------------------------------------------------------------------------
# Data-layer tests (require live SQLite connection)
# ---------------------------------------------------------------------------


@dbtest
def test_attached_db_in_databases_list(executor):
    """After ATTACH, executor.databases() should include the new schema name."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        aux_path = f.name

    try:
        # Create a table in the aux database
        aux_conn = db_connection(aux_path)
        aux_conn.execute("CREATE TABLE orders(id INTEGER, total REAL)")
        aux_conn.close()

        run(executor, f"ATTACH DATABASE '{aux_path}' AS aux")

        databases = list(executor.databases())
        assert "main" in databases
        assert "aux" in databases
    finally:
        run(executor, "DETACH DATABASE aux")
        if os.path.exists(aux_path):
            os.remove(aux_path)


@dbtest
def test_attached_db_tables(executor):
    """executor.tables() should yield (schema, table) for both main and aux."""
    run(executor, "CREATE TABLE users(id INTEGER, name TEXT)")

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        aux_path = f.name

    try:
        aux_conn = db_connection(aux_path)
        aux_conn.execute("CREATE TABLE orders(id INTEGER, total REAL)")
        aux_conn.close()

        run(executor, f"ATTACH DATABASE '{aux_path}' AS aux")

        tables = set(executor.tables())
        assert ("main", "users") in tables
        assert ("aux", "orders") in tables
    finally:
        run(executor, "DETACH DATABASE aux")
        if os.path.exists(aux_path):
            os.remove(aux_path)


@dbtest
def test_attached_db_table_columns(executor):
    """executor.table_columns() should yield (schema, table, col) for all DBs."""
    run(executor, "CREATE TABLE users(id INTEGER, name TEXT)")

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        aux_path = f.name

    try:
        aux_conn = db_connection(aux_path)
        aux_conn.execute("CREATE TABLE orders(id INTEGER, total REAL)")
        aux_conn.close()

        run(executor, f"ATTACH DATABASE '{aux_path}' AS aux")

        cols = set(executor.table_columns())
        assert ("main", "users", "id") in cols
        assert ("main", "users", "name") in cols
        assert ("aux", "orders", "id") in cols
        assert ("aux", "orders", "total") in cols
    finally:
        run(executor, "DETACH DATABASE aux")
        if os.path.exists(aux_path):
            os.remove(aux_path)


@dbtest
def test_same_table_name_in_main_and_aux(executor):
    """When main and aux both have a 'users' table, columns should differ."""
    run(executor, "CREATE TABLE users(id INTEGER, name TEXT)")

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        aux_path = f.name

    try:
        aux_conn = db_connection(aux_path)
        aux_conn.execute("CREATE TABLE users(id INTEGER, email TEXT, age INTEGER)")
        aux_conn.close()

        run(executor, f"ATTACH DATABASE '{aux_path}' AS aux")

        cols = set(executor.table_columns())
        # main.users columns
        assert ("main", "users", "id") in cols
        assert ("main", "users", "name") in cols
        # aux.users columns
        assert ("aux", "users", "id") in cols
        assert ("aux", "users", "email") in cols
        assert ("aux", "users", "age") in cols
        # main should NOT have aux-only columns
        assert ("main", "users", "email") not in cols
        assert ("main", "users", "age") not in cols
    finally:
        run(executor, "DETACH DATABASE aux")
        if os.path.exists(aux_path):
            os.remove(aux_path)


# ---------------------------------------------------------------------------
# Completer tests (pure in-memory metadata, no live DB needed)
# ---------------------------------------------------------------------------


@pytest.fixture
def complete_event():
    return Mock()


@pytest.fixture
def completer_with_attached_db():
    """Build a completer with 'main' and 'aux' schemas populated."""
    comp = SQLCompleter()

    # Register both schemas
    comp.extend_schemata("main")
    comp.extend_schemata("aux")
    comp.set_dbname("main")

    # Populate main.users(id, name) and aux.orders(id, total)
    comp.extend_relations(
        [("main", "users"), ("aux", "orders")],
        kind="tables",
    )
    comp.extend_columns(
        [
            ("main", "users", "id"),
            ("main", "users", "name"),
            ("aux", "orders", "id"),
            ("aux", "orders", "total"),
        ],
        kind="tables",
    )
    return comp


@pytest.fixture
def completer_same_table_name():
    """Build a completer where main and aux both have a 'users' table with different columns."""
    comp = SQLCompleter()

    comp.extend_schemata("main")
    comp.extend_schemata("aux")
    comp.set_dbname("main")

    comp.extend_relations(
        [("main", "users"), ("aux", "users")],
        kind="tables",
    )
    comp.extend_columns(
        [
            ("main", "users", "id"),
            ("main", "users", "name"),
            ("aux", "users", "id"),
            ("aux", "users", "email"),
            ("aux", "users", "age"),
        ],
        kind="tables",
    )
    return comp


def test_table_completion_after_schema_dot(completer_with_attached_db, complete_event):
    """'SELECT * FROM aux.' should suggest tables from the aux schema."""
    text = "SELECT * FROM aux."
    result = list(
        completer_with_attached_db.get_completions(
            Document(text=text, cursor_position=len(text)), complete_event
        )
    )
    table_texts = [c.text for c in result]
    assert "orders" in table_texts
    # Should NOT include tables from main schema
    assert "users" not in table_texts


def test_table_completion_after_main_dot(completer_with_attached_db, complete_event):
    """'SELECT * FROM main.' should suggest tables from the main schema."""
    text = "SELECT * FROM main."
    result = list(
        completer_with_attached_db.get_completions(
            Document(text=text, cursor_position=len(text)), complete_event
        )
    )
    table_texts = [c.text for c in result]
    assert "users" in table_texts
    assert "orders" not in table_texts


def test_column_completion_from_attached_table(completer_with_attached_db, complete_event):
    """'SELECT * FROM aux.orders' should suggest aux.orders columns."""
    text = "SELECT  FROM aux.orders"
    position = len("SELECT ")
    result = list(
        completer_with_attached_db.get_completions(
            Document(text=text, cursor_position=position), complete_event
        )
    )
    col_texts = [c.text for c in result]
    assert "*" in col_texts
    assert "id" in col_texts
    # "total" is a built-in function name, so it gets backtick-escaped
    assert "`total`" in col_texts


def test_column_completion_with_schema_dot(completer_with_attached_db, complete_event):
    """'SELECT aux.orders. FROM aux.orders' should suggest aux.orders columns."""
    text = "SELECT aux.orders. FROM aux.orders"
    position = len("SELECT aux.orders.")
    result = list(
        completer_with_attached_db.get_completions(
            Document(text=text, cursor_position=position), complete_event
        )
    )
    col_texts = [c.text for c in result]
    assert "*" in col_texts
    assert "id" in col_texts
    assert "`total`" in col_texts


# ---------------------------------------------------------------------------
# Same table name in main and aux
# ---------------------------------------------------------------------------


def test_same_table_main_columns(completer_same_table_name, complete_event):
    """'SELECT * FROM main.users' should suggest main.users columns (id, name)."""
    text = "SELECT  FROM main.users"
    position = len("SELECT ")
    result = list(
        completer_same_table_name.get_completions(
            Document(text=text, cursor_position=position), complete_event
        )
    )
    col_texts = [c.text for c in result]
    assert "id" in col_texts
    assert "name" in col_texts
    # These are aux-only columns
    assert "email" not in col_texts
    assert "age" not in col_texts


def test_same_table_aux_columns(completer_same_table_name, complete_event):
    """'SELECT * FROM aux.users' should suggest aux.users columns (id, email, age)."""
    text = "SELECT  FROM aux.users"
    position = len("SELECT ")
    result = list(
        completer_same_table_name.get_completions(
            Document(text=text, cursor_position=position), complete_event
        )
    )
    col_texts = [c.text for c in result]
    assert "id" in col_texts
    assert "email" in col_texts
    assert "age" in col_texts
    # This is main-only
    assert "name" not in col_texts


def test_same_table_dot_columns_main(completer_same_table_name, complete_event):
    """'SELECT main.users. FROM main.users' should show main columns."""
    text = "SELECT main.users. FROM main.users"
    position = len("SELECT main.users.")
    result = list(
        completer_same_table_name.get_completions(
            Document(text=text, cursor_position=position), complete_event
        )
    )
    col_texts = [c.text for c in result]
    assert "id" in col_texts
    assert "name" in col_texts
    assert "email" not in col_texts
    assert "age" not in col_texts


def test_same_table_dot_columns_aux(completer_same_table_name, complete_event):
    """'SELECT aux.users. FROM aux.users' should show aux columns."""
    text = "SELECT aux.users. FROM aux.users"
    position = len("SELECT aux.users.")
    result = list(
        completer_same_table_name.get_completions(
            Document(text=text, cursor_position=position), complete_event
        )
    )
    col_texts = [c.text for c in result]
    assert "id" in col_texts
    assert "email" in col_texts
    assert "age" in col_texts
    assert "name" not in col_texts


# ---------------------------------------------------------------------------
# need_completion_refresh
# ---------------------------------------------------------------------------


def test_attach_triggers_completion_refresh():
    assert need_completion_refresh("ATTACH DATABASE 'foo.db' AS aux") is True


def test_detach_triggers_completion_refresh():
    assert need_completion_refresh("DETACH DATABASE aux") is True


def test_select_does_not_trigger_refresh():
    assert need_completion_refresh("SELECT * FROM users") is False
