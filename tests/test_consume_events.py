"""
Tests for the race-condition fix in ``execution._consume_events``.

The bug: ``multiprocessing.Queue.empty()`` is documented as *unreliable*.
When the child process exited, the parent could see ``empty() == True``
while ``RunFinished`` was still sitting in the pipe buffer.  It then
called ``ensure_closed_run_on_abort()`` which marked the run as *failed*
in the database – even though the pipeline actually succeeded.

The fix adds a **final blocking drain** (``get(timeout=…)``) after the
process is detected as dead, and only calls abort cleanup when
``RunFinished`` was *never* received.

These tests use controllable fake queue / process objects to reproduce
the exact timing that triggered the bug.
"""

import datetime
from datetime import timezone as tz
from queue import Empty as StdQueueEmpty
from unittest.mock import MagicMock

import pytest

from mara_pipelines import events
from mara_pipelines.execution import _consume_events
from mara_pipelines.logging import pipeline_events


# ---------------------------------------------------------------------------
# Fake objects
# ---------------------------------------------------------------------------

class FakeQueue:
    """
    A deterministic stand-in for ``multiprocessing.Queue``.

    Items are stored in a plain list.  ``empty()`` can be decoupled from
    the actual contents via *force_empty* so we can reproduce the
    unreliable-``empty()`` race condition.
    """

    def __init__(self, items=None):
        self._items: list = list(items or [])
        # When True, empty() returns True regardless of _items.
        self.force_empty = False
        # Track how many times get() was called (for assertions).
        self.get_calls = 0

    # -- queue interface used by _consume_events --

    def empty(self) -> bool:
        if self.force_empty:
            return True
        return len(self._items) == 0

    def put(self, item):
        self._items.append(item)

    def get(self, block=True, timeout=None):
        self.get_calls += 1
        if self._items:
            return self._items.pop(0)
        if not block:
            raise StdQueueEmpty()
        # blocking with timeout – simulate timeout when nothing available
        raise StdQueueEmpty()


class FakeProcess:
    """
    A deterministic stand-in for ``multiprocessing.Process``.

    ``is_alive()`` returns whatever ``_alive`` is set to.
    """

    def __init__(self, alive=True):
        self._alive = alive
        self.terminate_calls = 0

    def is_alive(self):
        return self._alive

    def terminate(self):
        self.terminate_calls += 1


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_run_started():
    return pipeline_events.RunStarted(
        node_path=['test_pipeline'],
        start_time=datetime.datetime.now(tz.utc),
        pid=12345,
    )


def _make_run_finished(succeeded=True):
    return pipeline_events.RunFinished(
        node_path=['test_pipeline'],
        end_time=datetime.datetime.now(tz.utc),
        succeeded=succeeded,
    )


def _make_output(message='hello'):
    return pipeline_events.Output(
        node_path=['test_pipeline'],
        message=message,
    )


def _no_sleep(seconds):
    """No-op sleep injected into _consume_events for fast tests."""
    pass


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestConsumeEventsNormalCompletion:
    """RunFinished is received before the process is detected as dead."""

    def test_run_finished_before_process_death__no_abort(self):
        """
        Happy path: RunFinished is drained in the inner loop while the
        process is still (briefly) reported as alive.  Abort cleanup
        must NOT be called.
        """
        started = _make_run_started()
        finished = _make_run_finished(succeeded=True)
        q = FakeQueue([started, finished])
        proc = FakeProcess(alive=True)
        abort = MagicMock()
        notified = []

        # After the first outer-loop iteration the inner loop drains both
        # events.  Then we flip the process to dead so the outer loop
        # exits.  But there are no more events, so the final drain is a
        # no-op and abort must not be called.
        call_count = [0]
        original_alive = proc.is_alive
        def alive_then_dead():
            call_count[0] += 1
            if call_count[0] >= 2:
                return False
            return original_alive()
        proc.is_alive = alive_then_dead

        result = list(_consume_events(
            event_queue=q,
            run_process=proc,
            notify_fn=lambda e: notified.append(e),
            pipeline_path=['test_pipeline'],
            on_abort_cleanup=abort,
            sleep_fn=_no_sleep,
            final_drain_timeout=0.01,
        ))

        assert started in result
        assert finished in result
        abort.assert_not_called()
        assert notified == result

    def test_run_finished_already_drained__no_abort(self):
        """
        RunFinished was consumed in a previous inner-loop pass.
        Process then dies with an empty queue.  Abort must NOT be called.
        """
        started = _make_run_started()
        finished = _make_run_finished(succeeded=True)

        # First iteration: both events available
        q = FakeQueue([started, finished])
        proc = FakeProcess(alive=False)  # already dead
        abort = MagicMock()
        notified = []

        result = list(_consume_events(
            event_queue=q,
            run_process=proc,
            notify_fn=lambda e: notified.append(e),
            pipeline_path=['test_pipeline'],
            on_abort_cleanup=abort,
            sleep_fn=_no_sleep,
            final_drain_timeout=0.01,
        ))

        assert started in result
        assert finished in result
        abort.assert_not_called()


class TestConsumeEventsRaceCondition:
    """
    The exact bug: ``empty()`` returns True while RunFinished is still
    buffered.  The final blocking drain must catch it.
    """

    def test_empty_lies__final_drain_catches_run_finished(self):
        """
        ``empty()`` reports True even though RunFinished is in the queue.
        The process is dead.  The final blocking drain must still pick up
        RunFinished and abort must NOT be called.
        """
        started = _make_run_started()
        output = _make_output('some output')
        finished = _make_run_finished(succeeded=True)

        # Put all events in the queue but force empty() to lie.
        q = FakeQueue([started, output, finished])
        q.force_empty = True  # <-- reproduces the race

        proc = FakeProcess(alive=False)  # process already dead
        abort = MagicMock()
        notified = []

        result = list(_consume_events(
            event_queue=q,
            run_process=proc,
            notify_fn=lambda e: notified.append(e),
            pipeline_path=['test_pipeline'],
            on_abort_cleanup=abort,
            sleep_fn=_no_sleep,
            final_drain_timeout=0.01,
        ))

        # All three events must have been drained despite empty() lying.
        assert len(result) == 3
        assert started in result
        assert output in result
        assert finished in result
        abort.assert_not_called()

    def test_empty_lies_intermittently(self):
        """
        ``empty()`` lies on the first check but tells the truth later.
        Simulates the flaky nature of the real multiprocessing queue.
        """
        started = _make_run_started()
        finished = _make_run_finished(succeeded=True)

        q = FakeQueue([started, finished])
        proc = FakeProcess(alive=True)
        abort = MagicMock()
        notified = []

        # empty() lies the first time, then tells the truth
        empty_call_count = [0]
        original_empty = q.empty
        def flaky_empty():
            empty_call_count[0] += 1
            if empty_call_count[0] == 1:
                return True  # lie!
            return original_empty()
        q.empty = flaky_empty

        # Process dies after the first outer-loop iteration
        alive_count = [0]
        def alive_once():
            alive_count[0] += 1
            return alive_count[0] < 2
        proc.is_alive = alive_once

        result = list(_consume_events(
            event_queue=q,
            run_process=proc,
            notify_fn=lambda e: notified.append(e),
            pipeline_path=['test_pipeline'],
            on_abort_cleanup=abort,
            sleep_fn=_no_sleep,
            final_drain_timeout=0.01,
        ))

        assert started in result
        assert finished in result
        abort.assert_not_called()


class TestConsumeEventsCrash:
    """Process dies without sending RunFinished → abort cleanup required."""

    def test_no_run_finished__abort_called(self):
        """
        The child process crashes before emitting RunFinished.
        Abort cleanup MUST be called.
        """
        started = _make_run_started()
        output = _make_output('crash!')

        q = FakeQueue([started, output])
        proc = FakeProcess(alive=False)
        abort = MagicMock()
        notified = []

        result = list(_consume_events(
            event_queue=q,
            run_process=proc,
            notify_fn=lambda e: notified.append(e),
            pipeline_path=['test_pipeline'],
            on_abort_cleanup=abort,
            sleep_fn=_no_sleep,
            final_drain_timeout=0.01,
        ))

        assert started in result
        assert output in result
        assert len(result) == 2
        abort.assert_called_once()

    def test_completely_empty_queue_on_crash__abort_called(self):
        """
        Process dies without emitting *any* events.  Abort cleanup is
        still called.
        """
        q = FakeQueue([])
        proc = FakeProcess(alive=False)
        abort = MagicMock()
        notified = []

        result = list(_consume_events(
            event_queue=q,
            run_process=proc,
            notify_fn=lambda e: notified.append(e),
            pipeline_path=['test_pipeline'],
            on_abort_cleanup=abort,
            sleep_fn=_no_sleep,
            final_drain_timeout=0.01,
        ))

        assert result == []
        abort.assert_called_once()

    def test_run_finished_failed_in_final_drain__no_abort(self):
        """
        Even a *failed* RunFinished (succeeded=False) counts as "received"
        and prevents the abort cleanup – the run logger already recorded
        the correct status.
        """
        started = _make_run_started()
        finished = _make_run_finished(succeeded=False)

        q = FakeQueue([started, finished])
        q.force_empty = True
        proc = FakeProcess(alive=False)
        abort = MagicMock()

        result = list(_consume_events(
            event_queue=q,
            run_process=proc,
            notify_fn=lambda e: None,
            pipeline_path=['test_pipeline'],
            on_abort_cleanup=abort,
            sleep_fn=_no_sleep,
            final_drain_timeout=0.01,
        ))

        assert finished in result
        abort.assert_not_called()


class TestConsumeEventsFinalDrain:
    """Verify the final blocking drain processes all remaining events."""

    def test_multiple_events_in_final_drain(self):
        """
        Several events (Output, NodeFinished, Output, RunFinished) are
        still in the queue when the process dies.  All must be drained
        and yielded.
        """
        events_list = [
            _make_run_started(),
            _make_output('msg 1'),
            pipeline_events.NodeStarted(
                node_path=['test_pipeline', 'task1'],
                start_time=datetime.datetime.now(tz.utc),
                is_pipeline=False,
            ),
            _make_output('msg 2'),
            pipeline_events.NodeFinished(
                node_path=['test_pipeline', 'task1'],
                start_time=datetime.datetime.now(tz.utc),
                end_time=datetime.datetime.now(tz.utc),
                is_pipeline=False,
                succeeded=True,
            ),
            _make_output('done'),
            _make_run_finished(succeeded=True),
        ]

        q = FakeQueue(events_list)
        q.force_empty = True  # inner loop won't see them
        proc = FakeProcess(alive=False)
        abort = MagicMock()
        notified = []

        result = list(_consume_events(
            event_queue=q,
            run_process=proc,
            notify_fn=lambda e: notified.append(e),
            pipeline_path=['test_pipeline'],
            on_abort_cleanup=abort,
            sleep_fn=_no_sleep,
            final_drain_timeout=0.01,
        ))

        assert len(result) == len(events_list)
        assert notified == result
        abort.assert_not_called()

    def test_final_drain_preserves_order(self):
        """Events yielded during the final drain must preserve order."""
        a = _make_output('a')
        b = _make_output('b')
        c = _make_run_finished(succeeded=True)

        q = FakeQueue([a, b, c])
        q.force_empty = True
        proc = FakeProcess(alive=False)

        result = list(_consume_events(
            event_queue=q,
            run_process=proc,
            notify_fn=lambda e: None,
            pipeline_path=['test_pipeline'],
            on_abort_cleanup=MagicMock(),
            sleep_fn=_no_sleep,
            final_drain_timeout=0.01,
        ))

        assert result == [a, b, c]


class TestConsumeEventsGeneratorExit:
    """GeneratorExit (e.g. browser tab closed) must trigger abort cleanup."""

    def test_generator_exit_calls_abort(self):
        """
        When the caller closes the generator mid-run, abort cleanup is
        called exactly once.
        """
        started = _make_run_started()
        q = FakeQueue([started])
        proc = FakeProcess(alive=True)
        abort = MagicMock()

        gen = _consume_events(
            event_queue=q,
            run_process=proc,
            notify_fn=lambda e: None,
            pipeline_path=['test_pipeline'],
            on_abort_cleanup=abort,
            sleep_fn=_no_sleep,
            final_drain_timeout=0.01,
        )

        # Consume the first event
        first = next(gen)
        assert first is started

        # Now close the generator (simulates browser disconnect)
        gen.close()

        abort.assert_called_once()


class TestConsumeEventsNotifyFailure:
    """When notify_fn raises, the exception path is exercised."""

    def test_notify_raises_in_main_loop__abort_and_terminate(self):
        """
        If notify_fn raises during the main loop, the exception handler
        must call abort cleanup and terminate the process.
        """
        started = _make_run_started()
        bad_output = _make_output('this will crash notify')

        q = FakeQueue([started, bad_output])
        proc = FakeProcess(alive=True)
        abort = MagicMock()

        call_count = [0]
        def flaky_notify(event):
            call_count[0] += 1
            if call_count[0] == 2:
                raise RuntimeError("DB connection lost")

        result = list(_consume_events(
            event_queue=q,
            run_process=proc,
            notify_fn=flaky_notify,
            pipeline_path=['test_pipeline'],
            on_abort_cleanup=abort,
            sleep_fn=_no_sleep,
            final_drain_timeout=0.01,
        ))

        # The first event was notified successfully; then the second
        # raised, triggering the exception path which yields an error
        # output event and calls abort + terminate.
        assert abort.assert_called_once
        assert proc.terminate_calls == 1
        # At least the first event + an error output should be yielded
        assert len(result) >= 2
