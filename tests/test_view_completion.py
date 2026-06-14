"""End-to-end tests for view completion with a real SQLite database.

Verifies that after CREATE VIEW, the view name and its columns are
properly populated in the completer metadata and returned as completions.
"""

from __future__ import annotations

import os
from unittest.mock import Mock

import pytest
from prompt_toolkit.document import Document

import litecli.sqlexecute
from litecli.completion_refresher import CompletionRefresher
from litecli.sqlcompleter import SQLCompleter
from tests.utils import run

DB_FILE = "_test_view_completion.sqlite3"


@pytest.fixture
def view_executor(tmp_path):
    """Create a real SQLExecute backed by a file-based SQLite database."""
    db_path = str(tmp_path / DB_FILE)
    executor = litecli.sqlexecute.SQLExecute(database=db_path)
    yield executor
    if executor.conn:
        executor.conn.close()
    if os.path.exists(db_path):
        os.remove(db_path)


def _do_refresh(executor: litecli.sqlexecute.SQLExecute) -> SQLCompleter:
    """Build a completer by running all refresher functions synchronously.

    Uses the same connection as *executor* so that file-backed databases work
    correctly (unlike the :memory: threading workaround).
    """
    completer = SQLCompleter()
    for refresher_fn in CompletionRefresher.refreshers.values():
        refresher_fn(completer, executor)
    return completer


def _completions_for(completer: SQLCompleter, full_text: str, text_before_cursor: str) -> list[str]:
    """Return completion text strings for a given SQL input.

    *text_before_cursor* is the portion up to the cursor; it may be shorter
    than *full_text* (e.g. when the cursor sits right after a dot).
    """
    doc = Document(text=full_text, cursor_position=len(text_before_cursor))
    completions = list(completer.get_completions(doc, Mock()))
    return [c.text for c in completions]


# ---------------------------------------------------------------------------
# View name completion tests
# ---------------------------------------------------------------------------


def test_view_name_completes_after_from(view_executor):
    """View names should appear in completions after FROM."""
    run(view_executor, "CREATE TABLE users(id INTEGER, name TEXT, email TEXT)")
    run(view_executor, "CREATE VIEW active_users AS SELECT id, name FROM users")

    comp = _do_refresh(view_executor)

    text = "SELECT * FROM "
    texts = _completions_for(comp, text, text)
    assert "active_users" in texts, "View 'active_users' should appear after FROM"
    assert "users" in texts, "Table 'users' should also appear after FROM"


def test_view_name_completes_after_join(view_executor):
    """View names should appear in completions after JOIN."""
    run(view_executor, "CREATE TABLE orders(id INTEGER, user_id INTEGER)")
    run(view_executor, "CREATE TABLE users(id INTEGER, name TEXT)")
    run(
        view_executor,
        "CREATE VIEW user_orders AS SELECT o.id, u.name FROM orders o JOIN users u ON o.user_id = u.id",
    )

    comp = _do_refresh(view_executor)

    text = "SELECT * FROM orders JOIN "
    texts = _completions_for(comp, text, text)
    assert "user_orders" in texts, "View 'user_orders' should appear after JOIN"
    assert "users" in texts


def test_multiple_views_complete(view_executor):
    """Multiple views should all appear in completions."""
    run(view_executor, "CREATE TABLE t(a INTEGER, b TEXT)")
    run(view_executor, "CREATE VIEW v1 AS SELECT a FROM t")
    run(view_executor, "CREATE VIEW v2 AS SELECT b FROM t")
    run(view_executor, "CREATE VIEW v3 AS SELECT a, b FROM t")

    comp = _do_refresh(view_executor)

    text = "SELECT * FROM "
    texts = _completions_for(comp, text, text)
    for view_name in ("v1", "v2", "v3"):
        assert view_name in texts, f"View '{view_name}' should appear after FROM"
    assert "t" in texts, "Table 't' should also appear"


# ---------------------------------------------------------------------------
# View column completion tests
# ---------------------------------------------------------------------------


def test_view_column_completes_with_dot(view_executor):
    """Columns of a view should appear after 'viewname.'."""
    run(view_executor, "CREATE TABLE users(id INTEGER, name TEXT, email TEXT)")
    run(view_executor, "CREATE VIEW active_users AS SELECT id, name FROM users")

    comp = _do_refresh(view_executor)

    # Cursor must sit right after the dot for dot-completion to trigger.
    full = "SELECT active_users. FROM active_users"
    cursor_text = "SELECT active_users."
    texts = _completions_for(comp, full, cursor_text)
    assert "id" in texts, "Column 'id' of view should appear after dot"
    assert "name" in texts, "Column 'name' of view should appear after dot"
    # email is NOT in the view, only in the underlying table
    assert "email" not in texts, "Column 'email' should NOT appear (not in view)"


def test_view_column_completes_with_alias(view_executor):
    """Columns of a view should appear after 'alias.'."""
    run(view_executor, "CREATE TABLE products(id INTEGER, title TEXT, price REAL)")
    run(
        view_executor,
        "CREATE VIEW cheap_products AS SELECT id, title, price FROM products WHERE price < 100",
    )

    comp = _do_refresh(view_executor)

    full = "SELECT p. FROM cheap_products p"
    cursor_text = "SELECT p."
    texts = _completions_for(comp, full, cursor_text)
    assert "id" in texts
    assert "title" in texts
    assert "price" in texts


def test_view_column_in_select_clause(view_executor):
    """View columns should be suggested in SELECT clause when FROM references the view."""
    run(view_executor, "CREATE TABLE items(id INTEGER, label TEXT, qty INTEGER)")
    run(view_executor, "CREATE VIEW item_summary AS SELECT label, qty FROM items")

    comp = _do_refresh(view_executor)

    # Cursor between SELECT and FROM — double space with cursor in the gap.
    full = "SELECT  FROM item_summary"
    cursor_text = "SELECT "
    texts = _completions_for(comp, full, cursor_text)
    assert "label" in texts, "Column 'label' should be suggested in SELECT"
    assert "qty" in texts, "Column 'qty' should be suggested in SELECT"


def test_view_and_table_columns_dont_leak(view_executor):
    """A view's columns should not leak into a table's column completions and vice versa."""
    run(view_executor, "CREATE TABLE employees(emp_id INTEGER, dept TEXT)")
    run(view_executor, "CREATE VIEW emp_names AS SELECT emp_id FROM employees")

    comp = _do_refresh(view_executor)

    # After employees., only table columns should show
    full_t = "SELECT employees. FROM employees"
    table_cols = _completions_for(comp, full_t, "SELECT employees.")
    assert "emp_id" in table_cols
    assert "dept" in table_cols

    # After emp_names., only view columns should show
    full_v = "SELECT emp_names. FROM emp_names"
    view_cols = _completions_for(comp, full_v, "SELECT emp_names.")
    assert "emp_id" in view_cols
    # dept is NOT in the view
    assert "dept" not in view_cols


# ---------------------------------------------------------------------------
# Metadata separation tests
# ---------------------------------------------------------------------------


def test_dbmetadata_views_populated(view_executor):
    """After refresh, dbmetadata['views'] should contain the view entries."""
    run(view_executor, "CREATE TABLE t(x INTEGER)")
    run(view_executor, "CREATE VIEW v AS SELECT x FROM t")

    comp = _do_refresh(view_executor)

    dbname = comp.dbname
    assert dbname in comp.dbmetadata["views"], "Schema should be present in views metadata"
    assert "v" in comp.dbmetadata["views"][dbname], "View 'v' should be in views metadata"
    assert "x" in comp.dbmetadata["views"][dbname]["v"], "Column 'x' should be in view metadata"


def test_dbmetadata_tables_no_views(view_executor):
    """After refresh, views should NOT appear in dbmetadata['tables']."""
    run(view_executor, "CREATE TABLE t(x INTEGER)")
    run(view_executor, "CREATE VIEW v AS SELECT x FROM t")

    comp = _do_refresh(view_executor)

    dbname = comp.dbname
    assert "t" in comp.dbmetadata["tables"][dbname], "Table 't' should be in tables metadata"
    assert "v" not in comp.dbmetadata["tables"][dbname], "View 'v' should NOT be in tables metadata"


def test_dbmetadata_views_no_tables(view_executor):
    """After refresh, tables should NOT appear in dbmetadata['views']."""
    run(view_executor, "CREATE TABLE t(x INTEGER)")
    run(view_executor, "CREATE VIEW v AS SELECT x FROM t")

    comp = _do_refresh(view_executor)

    dbname = comp.dbname
    assert "t" not in comp.dbmetadata["views"][dbname], "Table 't' should NOT be in views metadata"
    assert "v" in comp.dbmetadata["views"][dbname], "View 'v' should be in views metadata"


# ---------------------------------------------------------------------------
# CREATE VIEW refresh trigger test
# ---------------------------------------------------------------------------


def test_create_view_triggers_refresh(view_executor):
    """After CREATE VIEW, a refresh should pick up the new view."""
    run(view_executor, "CREATE TABLE src(a INTEGER, b TEXT)")

    comp_before = _do_refresh(view_executor)
    text = "SELECT * FROM "
    texts_before = _completions_for(comp_before, text, text)
    assert "src" in texts_before

    # Now create a view
    run(view_executor, "CREATE VIEW src_view AS SELECT a FROM src")

    comp_after = _do_refresh(view_executor)
    texts_after = _completions_for(comp_after, text, text)
    assert "src_view" in texts_after, "Newly created view should appear after refresh"
    assert "src" in texts_after

    # And view columns should work via dot-completion
    col_texts = _completions_for(comp_after, "SELECT src_view. FROM src_view", "SELECT src_view.")
    assert "a" in col_texts


# ---------------------------------------------------------------------------
# DROP VIEW test
# ---------------------------------------------------------------------------


def test_drop_view_removes_from_completion(view_executor):
    """After DROP VIEW, the view should no longer appear in completions."""
    run(view_executor, "CREATE TABLE t(x INTEGER)")
    run(view_executor, "CREATE VIEW v AS SELECT x FROM t")

    comp_before = _do_refresh(view_executor)
    text = "SELECT * FROM "
    assert "v" in _completions_for(comp_before, text, text)

    run(view_executor, "DROP VIEW v")

    comp_after = _do_refresh(view_executor)
    texts_after = _completions_for(comp_after, text, text)
    assert "v" not in texts_after, "Dropped view should not appear in completions"
    assert "t" in texts_after, "Table should still be present"


# ---------------------------------------------------------------------------
# View with complex expressions
# ---------------------------------------------------------------------------


def test_view_with_aliased_columns(view_executor):
    """Views with aliased columns should expose those aliases as column names."""
    run(view_executor, "CREATE TABLE sales(amount REAL, quantity INTEGER)")
    run(
        view_executor,
        "CREATE VIEW sales_summary AS SELECT SUM(amount) AS total, COUNT(*) AS cnt FROM sales",
    )

    comp = _do_refresh(view_executor)

    full = "SELECT sales_summary. FROM sales_summary"
    col_texts = _completions_for(comp, full, "SELECT sales_summary.")
    assert "`total`" in col_texts, "Aliased column 'total' should appear (escaped as it clashes with function name)"
    assert "cnt" in col_texts, "Aliased column 'cnt' should appear"
