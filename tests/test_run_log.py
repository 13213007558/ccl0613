"""Regression tests for mara_pipelines.logging.run_log.RunLogger.

These tests drive the ``RunLogger`` event handler with a fake ``mara_db``
cursor so that no real database is required. They guard against a regression
where a task that produces no output crashed the whole pipeline run (the
``data_integration_node_output`` INSERT was built even when there was nothing
to insert), which in turn rolled back / lost the node run status update.
"""

import contextlib
import sys
import types

import pytest

from mara_pipelines.logging import pipeline_events
from mara_pipelines.logging.run_log import RunLogger


class FakeCursor:
    """Records every executed statement instead of talking to a database."""

    def __init__(self):
        self.executed = []  # list of (sql, params)

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        # Used to read back run_id / node_run_id RETURNING values.
        return (1,)

    def fetchall(self):
        return []

    def mogrify(self, sql, params):
        # psycopg2's mogrify returns bytes; mimic that closely enough.
        return (sql % params).encode('utf-8')

    def inserts_into(self, table):
        return [sql for sql, _ in self.executed
                if f'INSERT INTO {table}' in sql]

    def updates_of(self, table):
        return [(sql, params) for sql, params in self.executed
                if f'UPDATE {table}' in sql]


@pytest.fixture
def fake_cursor(monkeypatch):
    """Patch ``mara_db.dbs.cursor_context`` to yield a recording cursor.

    ``RunLogger.handle_event`` does ``import mara_db.dbs`` lazily, so injecting
    fakes into ``sys.modules`` is enough and works even when ``mara_db`` is not
    installed in the test environment.
    """
    cursor = FakeCursor()

    @contextlib.contextmanager
    def cursor_context(alias):
        yield cursor

    fake_dbs = types.ModuleType('mara_db.dbs')
    fake_dbs.cursor_context = cursor_context
    fake_mara_db = types.ModuleType('mara_db')
    fake_mara_db.dbs = fake_dbs

    monkeypatch.setitem(sys.modules, 'mara_db', fake_mara_db)
    monkeypatch.setitem(sys.modules, 'mara_db.dbs', fake_dbs)

    return cursor


def _now():
    import datetime
    return datetime.datetime(2026, 6, 13, 12, 0, 0)


def test_node_without_output_still_records_node_run_status(fake_cursor):
    """A task that emits no output must not fail the run.

    The node run status (end_time / succeeded) still has to be written, and no
    empty ``data_integration_node_output`` INSERT may be attempted.
    """
    logger = RunLogger()
    node_path = ['pl', 'task_without_output']

    # Whole run where *no* node ever emits an Output event. Before the fix this
    # raised AttributeError ('NoneType' has no 'get') and failed the run.
    logger.handle_event(pipeline_events.RunStarted(node_path=['pl'], start_time=_now(), pid=123))
    logger.handle_event(pipeline_events.NodeStarted(node_path=node_path, start_time=_now(), is_pipeline=False))
    logger.handle_event(pipeline_events.NodeFinished(
        node_path=node_path, start_time=_now(), end_time=_now(), is_pipeline=False, succeeded=True))
    logger.handle_event(pipeline_events.RunFinished(node_path=['pl'], end_time=_now(), succeeded=True))

    # Node run status was recorded ...
    node_run_updates = fake_cursor.updates_of('data_integration_node_run')
    assert any(params[3] == node_path and params[1] is True for _, params in node_run_updates), \
        'expected the node run status UPDATE to be executed for the no-output task'

    # ... and no node_output INSERT was attempted for an output-less run.
    assert fake_cursor.inserts_into('data_integration_node_output') == [], \
        'no node_output INSERT should happen when there is no output'


def test_node_with_output_still_saves_log(fake_cursor):
    """A task that emits output keeps having its log saved, even when another
    task in the same run produced no output."""
    logger = RunLogger()
    output_path = ['pl', 'task_with_output']
    silent_path = ['pl', 'task_without_output']

    logger.handle_event(pipeline_events.RunStarted(node_path=['pl'], start_time=_now(), pid=123))

    # Task that produces output.
    logger.handle_event(pipeline_events.NodeStarted(node_path=output_path, start_time=_now(), is_pipeline=False))
    logger.handle_event(pipeline_events.Output(node_path=output_path, message='hello world'))
    logger.handle_event(pipeline_events.NodeFinished(
        node_path=output_path, start_time=_now(), end_time=_now(), is_pipeline=False, succeeded=True))

    # Task in the same run that produces no output (node_output dict is now
    # non-empty but lacks this node's key -> the other failure mode).
    logger.handle_event(pipeline_events.NodeStarted(node_path=silent_path, start_time=_now(), is_pipeline=False))
    logger.handle_event(pipeline_events.NodeFinished(
        node_path=silent_path, start_time=_now(), end_time=_now(), is_pipeline=False, succeeded=True))

    logger.handle_event(pipeline_events.RunFinished(node_path=['pl'], end_time=_now(), succeeded=True))

    # Exactly one node_output INSERT, and it carries the output task's message.
    output_inserts = fake_cursor.inserts_into('data_integration_node_output')
    assert len(output_inserts) == 1, 'exactly one node_output INSERT expected (only the task with output)'
    assert 'hello world' in output_inserts[0], 'the output task message must be persisted'

    # Both tasks still got their node run status recorded.
    updated_paths = [params[3] for _, params in fake_cursor.updates_of('data_integration_node_run')]
    assert output_path in updated_paths
    assert silent_path in updated_paths
