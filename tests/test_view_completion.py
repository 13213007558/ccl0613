# coding: utf-8
"""Real SQLite scenario tests for view auto-completion refresh.

These tests drive an actual SQLite database through the same refresher
functions the application uses, then assert that ``CREATE VIEW`` results in
both the view name and the view columns being completed correctly (and kept
in the dedicated ``views`` bucket instead of being mixed into ``tables``).
"""

from unittest.mock import Mock

from prompt_toolkit.document import Document

from litecli.completion_refresher import refresh_schemata, refresh_tables, refresh_views
from litecli.sqlcompleter import SQLCompleter

from .utils import dbtest, run


def _build_completer(executor):
    """Populate a completer from a live executor like the refresher does."""
    completer = SQLCompleter()
    # Order matches CompletionRefresher: schemata sets up the dbname/buckets
    # before relations and columns are extended.
    refresh_schemata(completer, executor)
    refresh_tables(completer, executor)
    refresh_views(completer, executor)
    return completer


def _completion_texts(completer, text, position=None):
    if position is None:
        position = len(text)
    result = completer.get_completions(Document(text=text, cursor_position=position), Mock())
    return [completion.text for completion in result]


@dbtest
def test_create_view_populates_view_metadata(executor):
    run(executor, "create table employees(id integer, name text, dept text)")
    run(executor, "create view active_employees as select id, name from employees")

    completer = _build_completer(executor)
    db = executor.dbname

    # The view lives in the views bucket and is not mixed into tables.
    assert "active_employees" in completer.dbmetadata["views"][db]
    assert "active_employees" not in completer.dbmetadata["tables"][db]
    assert "employees" in completer.dbmetadata["tables"][db]

    # The view's columns are tracked under the views bucket, and only the
    # columns the view actually selects are present.
    view_cols = completer.dbmetadata["views"][db]["active_employees"]
    assert "id" in view_cols
    assert "name" in view_cols
    assert "dept" not in view_cols


@dbtest
def test_view_name_completion_after_from(executor):
    run(executor, "create table employees(id integer, name text)")
    run(executor, "create view active_employees as select id, name from employees")

    completer = _build_completer(executor)
    texts = _completion_texts(completer, "SELECT * FROM ")

    # A FROM clause should suggest both base tables and views.
    assert "active_employees" in texts
    assert "employees" in texts


@dbtest
def test_view_column_completion(executor):
    run(executor, "create table employees(id integer, name text, dept text)")
    run(executor, "create view active_employees as select id, name from employees")

    completer = _build_completer(executor)
    texts = _completion_texts(
        completer,
        "SELECT  from active_employees",
        position=len("SELECT "),
    )

    # Columns are resolved from the view, not from the underlying base table.
    assert "id" in texts
    assert "name" in texts
    assert "dept" not in texts


@dbtest
def test_view_columns_are_separate_from_table_columns(executor):
    # A base table and a view that share a column name must not bleed into
    # each other's column lists.
    run(executor, "create table employees(id integer, salary integer)")
    run(executor, "create view employee_names as select id from employees")

    completer = _build_completer(executor)

    table_cols = completer.populate_scoped_cols([(None, "employees", None)])
    view_cols = completer.populate_scoped_cols([(None, "employee_names", None)])

    assert "salary" in table_cols
    assert "salary" not in view_cols
    assert "id" in view_cols


@dbtest
def test_view_with_reserved_name_column_completion(executor):
    run(executor, "create table base(a text, b text)")
    # "select" is a reserved word; it must be quoted to be used as an identifier.
    run(executor, 'create view "select" as select a, b from base')

    completer = _build_completer(executor)
    db = executor.dbname

    # Reserved names are stored escaped (back-ticked) in the metadata.
    assert "`select`" in completer.dbmetadata["views"][db]

    # Column lookup must succeed even though the relation is referenced by its
    # raw (unescaped) name.
    cols = completer.populate_scoped_cols([(None, "select", None)])
    assert "a" in cols
    assert "b" in cols
