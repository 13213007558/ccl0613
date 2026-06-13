"""Regression tests for RunLogger handling of nodes with no output events.

The bug: when a node produced zero Output events between NodeStarted and
NodeFinished, RunLogger.handle_event() raised TypeError because
self.node_output.get(tuple(node_path)) returned None and the code tried
to iterate over it.  This caused the entire pipeline run to be marked as
failed even when the node itself succeeded.

These tests mock the database cursor so they can run without a real
PostgreSQL instance.
"""

import datetime
from contextlib import contextmanager
from unittest.mock import MagicMock, patch, call

import pytest

from mara_pipelines.logging.run_log import RunLogger
from mara_pipelines.logging import pipeline_events


def _make_cursor():
    """Create a mock cursor whose mogrify() returns bytes and fetchone() works."""
    cursor = MagicMock()
    # fetchone() returns a node_run_id row by default; individual tests can override
    cursor.fetchone.return_value = [1]
    # mogrify must return bytes so .decode('utf-8') works in the production code
    cursor.mogrify.side_effect = lambda fmt, args: str(args).encode('utf-8')
    return cursor


@contextmanager
def _cursor_context(_db_alias):
    """Replacement for mara_db.dbs.cursor_context that yields our mock cursor."""
    yield _cursor_context.cursor


def _patch_cursor():
    """Return a (patcher, cursor) pair.  Call patcher.start() / patcher.stop()."""
    cursor = _make_cursor()
    _cursor_context.cursor = cursor
    patcher = patch('mara_db.dbs.cursor_context', side_effect=_cursor_context)
    return patcher, cursor


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestRunLoggerNoOutput:
    """RunLogger must not crash when a node emits zero Output events."""

    def test_node_without_output_does_not_raise(self):
        """A NodeFinished with no preceding Output events must not raise."""
        logger = RunLogger()
        patcher, cursor = _patch_cursor()
        patcher.start()
        try:
            now = datetime.datetime.now()

            logger.handle_event(pipeline_events.RunStarted(
                node_path=['pipeline'], start_time=now, pid=1))

            logger.handle_event(pipeline_events.NodeStarted(
                node_path=['pipeline', 'silent_task'],
                start_time=now, is_pipeline=False))

            # This is the line that used to raise TypeError
            logger.handle_event(pipeline_events.NodeFinished(
                node_path=['pipeline', 'silent_task'],
                start_time=now, end_time=now,
                is_pipeline=False, succeeded=True))
        finally:
            patcher.stop()

    def test_node_without_output_updates_node_run(self):
        """The UPDATE on data_integration_node_run must still execute."""
        logger = RunLogger()
        patcher, cursor = _patch_cursor()
        patcher.start()
        try:
            now = datetime.datetime.now()

            logger.handle_event(pipeline_events.RunStarted(
                node_path=['pipeline'], start_time=now, pid=1))
            cursor.execute.reset_mock()  # forget the RunStarted INSERT

            logger.handle_event(pipeline_events.NodeStarted(
                node_path=['pipeline', 'silent_task'],
                start_time=now, is_pipeline=False))
            cursor.execute.reset_mock()  # forget the NodeStarted INSERT

            logger.handle_event(pipeline_events.NodeFinished(
                node_path=['pipeline', 'silent_task'],
                start_time=now, end_time=now,
                is_pipeline=False, succeeded=True))

            # Exactly one execute: the UPDATE on data_integration_node_run
            assert cursor.execute.call_count == 1
            sql = cursor.execute.call_args[0][0]
            assert 'UPDATE data_integration_node_run' in sql
        finally:
            patcher.stop()

    def test_node_without_output_skips_output_insert(self):
        """No INSERT into data_integration_node_output when there is no output."""
        logger = RunLogger()
        patcher, cursor = _patch_cursor()
        patcher.start()
        try:
            now = datetime.datetime.now()

            logger.handle_event(pipeline_events.RunStarted(
                node_path=['pipeline'], start_time=now, pid=1))
            logger.handle_event(pipeline_events.NodeStarted(
                node_path=['pipeline', 'silent_task'],
                start_time=now, is_pipeline=False))
            logger.handle_event(pipeline_events.NodeFinished(
                node_path=['pipeline', 'silent_task'],
                start_time=now, end_time=now,
                is_pipeline=False, succeeded=True))

            for c in cursor.execute.call_args_list:
                sql = c[0][0]
                assert 'INSERT INTO data_integration_node_output' not in sql
        finally:
            patcher.stop()

    def test_node_output_none_never_initialized(self):
        """Even if self.node_output was never initialized (None), no crash."""
        logger = RunLogger()
        assert logger.node_output is None  # precondition

        patcher, cursor = _patch_cursor()
        patcher.start()
        try:
            now = datetime.datetime.now()

            logger.handle_event(pipeline_events.RunStarted(
                node_path=['pipeline'], start_time=now, pid=1))
            logger.handle_event(pipeline_events.NodeStarted(
                node_path=['pipeline', 'task'],
                start_time=now, is_pipeline=False))

            # node_output is still None because no Output event was ever emitted
            assert logger.node_output is None

            # Must not raise AttributeError or TypeError
            logger.handle_event(pipeline_events.NodeFinished(
                node_path=['pipeline', 'task'],
                start_time=now, end_time=now,
                is_pipeline=False, succeeded=True))
        finally:
            patcher.stop()


class TestRunLoggerMixedOutput:
    """Mixing nodes with and without output must not break either path."""

    def test_mixed_nodes_preserve_output(self):
        """Output from one node is saved; absence of output on another is tolerated."""
        logger = RunLogger()
        patcher, cursor = _patch_cursor()
        patcher.start()
        try:
            now = datetime.datetime.now()

            logger.handle_event(pipeline_events.RunStarted(
                node_path=['pipeline'], start_time=now, pid=1))

            # ---- task_with_output ----
            logger.handle_event(pipeline_events.NodeStarted(
                node_path=['pipeline', 'task_with_output'],
                start_time=now, is_pipeline=False))

            logger.handle_event(pipeline_events.Output(
                node_path=['pipeline', 'task_with_output'],
                message='hello world'))

            cursor.execute.reset_mock()

            logger.handle_event(pipeline_events.NodeFinished(
                node_path=['pipeline', 'task_with_output'],
                start_time=now, end_time=now,
                is_pipeline=False, succeeded=True))

            # Should have 2 calls: UPDATE node_run + INSERT node_output
            assert cursor.execute.call_count == 2
            sqls = [c[0][0] for c in cursor.execute.call_args_list]
            assert any('UPDATE data_integration_node_run' in s for s in sqls)
            assert any('INSERT INTO data_integration_node_output' in s for s in sqls)

            # ---- task_without_output ----
            cursor.execute.reset_mock()

            logger.handle_event(pipeline_events.NodeStarted(
                node_path=['pipeline', 'task_without_output'],
                start_time=now, is_pipeline=False))

            cursor.execute.reset_mock()  # forget the NodeStarted INSERT

            logger.handle_event(pipeline_events.NodeFinished(
                node_path=['pipeline', 'task_without_output'],
                start_time=now, end_time=now,
                is_pipeline=False, succeeded=True))

            # Should have only 1 call: UPDATE node_run (no INSERT into output)
            assert cursor.execute.call_count == 1
            sql = cursor.execute.call_args[0][0]
            assert 'UPDATE data_integration_node_run' in sql

            # ---- second task_with_output ----
            cursor.execute.reset_mock()

            logger.handle_event(pipeline_events.NodeStarted(
                node_path=['pipeline', 'task_with_output_2'],
                start_time=now, is_pipeline=False))

            logger.handle_event(pipeline_events.Output(
                node_path=['pipeline', 'task_with_output_2'],
                message='still working'))

            cursor.execute.reset_mock()

            logger.handle_event(pipeline_events.NodeFinished(
                node_path=['pipeline', 'task_with_output_2'],
                start_time=now, end_time=now,
                is_pipeline=False, succeeded=True))

            # Should have 2 calls: UPDATE node_run + INSERT node_output
            assert cursor.execute.call_count == 2
            sqls = [c[0][0] for c in cursor.execute.call_args_list]
            assert any('UPDATE data_integration_node_run' in s for s in sqls)
            assert any('INSERT INTO data_integration_node_output' in s for s in sqls)
        finally:
            patcher.stop()

    def test_output_for_different_node_does_not_leak(self):
        """Output buffered for node A must not be inserted under node B's node_run."""
        logger = RunLogger()
        patcher, cursor = _patch_cursor()
        patcher.start()
        try:
            now = datetime.datetime.now()

            logger.handle_event(pipeline_events.RunStarted(
                node_path=['pipeline'], start_time=now, pid=1))

            # Node A emits output
            logger.handle_event(pipeline_events.NodeStarted(
                node_path=['pipeline', 'A'],
                start_time=now, is_pipeline=False))
            logger.handle_event(pipeline_events.Output(
                node_path=['pipeline', 'A'], message='from A'))
            logger.handle_event(pipeline_events.NodeFinished(
                node_path=['pipeline', 'A'],
                start_time=now, end_time=now,
                is_pipeline=False, succeeded=True))

            cursor.execute.reset_mock()

            # Node B emits NO output
            logger.handle_event(pipeline_events.NodeStarted(
                node_path=['pipeline', 'B'],
                start_time=now, is_pipeline=False))
            logger.handle_event(pipeline_events.NodeFinished(
                node_path=['pipeline', 'B'],
                start_time=now, end_time=now,
                is_pipeline=False, succeeded=True))

            # Node B must NOT trigger an INSERT into node_output
            for c in cursor.execute.call_args_list:
                sql = c[0][0]
                assert 'INSERT INTO data_integration_node_output' not in sql
        finally:
            patcher.stop()
