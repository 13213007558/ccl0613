import pytest

from mara_app.monkey_patch import patch

import mara_db.config
patch(mara_db.config.databases)(lambda: {})


def test_execute_without_db_success():
    """
    A simple test pipeline with a success run not using the mara database for logging.
    """
    from mara_pipelines.commands.python import RunFunction
    from mara_pipelines.pipelines import Pipeline, Task
    from mara_pipelines.cli import run_pipeline

    pipeline = Pipeline(
        id='test_execute_without_db',
        description="Tests if a pipeline can be executed without database")

    def command_function() -> bool:
        return True

    pipeline.add(
        Task(id='run_python_function',
             description="Runs a sample python function",
             commands=[RunFunction(function=command_function)]))

    assert run_pipeline(pipeline)


def test_execute_without_db_failed():
    """
    A simple test pipeline with a failed run not using the mara database for logging.
    """
    from mara_pipelines.commands.python import RunFunction
    from mara_pipelines.pipelines import Pipeline, Task
    from mara_pipelines.cli import run_pipeline

    pipeline = Pipeline(
        id='test_execute_without_db',
        description="Tests if a pipeline can be executed without database")

    def command_function() -> bool:
        return False

    pipeline.add(
        Task(id='run_python_function',
             description="Runs a sample python function",
             commands=[RunFunction(function=command_function)]))

    assert not run_pipeline(pipeline)


def test_demo_pipeline():
    """
    Run the demo pipeline
    """
    from mara_pipelines.pipelines import demo_pipeline
    from mara_pipelines.cli import run_pipeline

    pipeline = demo_pipeline()

    assert not run_pipeline(pipeline)


# ---------------------------------------------------------------------------
# Timing tests for `execution._consume_events` (the outer event consumption
# and run-logger cleanup loop). These use a controllable fake event queue and
# a fake process so the shutdown timing can be exercised deterministically,
# without forking real processes.
# ---------------------------------------------------------------------------

from queue import Empty as _Empty


class _FakeEventQueue:
    """A controllable stand-in for ``multiprocessing.Queue``.

    With ``unreliable_first_empty=True`` the first ``empty()`` call returns True
    even though an event is buffered. This reproduces the documented unreliability
    of ``multiprocessing.Queue.empty()``: the executor's final ``RunFinished`` event
    is in-flight but not yet visible, which is the race that caused finished runs to
    be recorded as failed.
    """

    def __init__(self, events=None, unreliable_first_empty=False):
        self._events = list(events or [])
        self._unreliable_first_empty = unreliable_first_empty
        self._empty_calls = 0

    def empty(self):
        self._empty_calls += 1
        if self._unreliable_first_empty and self._empty_calls == 1:
            return True
        return len(self._events) == 0

    def get(self, block=True, timeout=None):
        if not self._events:
            raise _Empty
        return self._events.pop(0)


class _FakeProcess:
    """A controllable stand-in for ``multiprocessing.Process``.

    Reports alive for the first ``alive_checks`` ``is_alive()`` calls, then dead.
    ``alive_checks=0`` means the process is already dead when the loop first checks.
    """

    def __init__(self, alive_checks=0):
        self._alive_checks = alive_checks
        self._checks = 0
        self.terminated = False

    def is_alive(self):
        self._checks += 1
        return self._checks <= self._alive_checks

    def terminate(self):
        self.terminated = True


class _RecordingRunLogger:
    """A run logger that just records the events it handled."""

    def __init__(self, run_id=1):
        self.run_id = run_id
        self.handled = []

    def handle_event(self, event):
        self.handled.append(event)


def test_normal_finish_with_unreliable_empty_does_not_trigger_abort_cleanup():
    """
    The executor finished (RunFinished is on the queue) but the process is already
    reported dead and ``empty()`` lies on the first check (the real-world race).
    The consumption loop must still drain RunFinished and must NOT run the abort
    cleanup, otherwise a run that actually succeeded gets recorded as failed.
    """
    import datetime
    from mara_pipelines import execution
    from mara_pipelines.logging import pipeline_events

    run_finished_event = pipeline_events.RunFinished(
        node_path=['test'], end_time=datetime.datetime.now(), succeeded=True)
    queue = _FakeEventQueue(events=[run_finished_event], unreliable_first_empty=True)
    process = _FakeProcess(alive_checks=0)  # already dead
    runlogger = _RecordingRunLogger()

    abort_calls = []
    consumed = list(execution._consume_events(
        event_queue=queue,
        run_process=process,
        runlogger=runlogger,
        pipeline_path=['test'],
        notify_all=runlogger.handle_event,
        ensure_closed_run_on_abort=lambda: abort_calls.append(True)))

    # RunFinished was consumed despite empty() lying on the first check
    assert run_finished_event in consumed
    assert run_finished_event in runlogger.handled
    # ... and crucially the abort cleanup must NOT have run for a finished pipeline
    assert abort_calls == []


def test_normal_finish_consumed_in_main_loop_does_not_trigger_abort_cleanup():
    """
    RunFinished is consumed by the regular (non-racy) drain while the process is
    still briefly alive; once the process is dead the loop must recognise the run
    finished normally and skip the abort cleanup.
    """
    import datetime
    from mara_pipelines import execution
    from mara_pipelines.logging import pipeline_events

    run_finished_event = pipeline_events.RunFinished(
        node_path=['test'], end_time=datetime.datetime.now(), succeeded=True)
    queue = _FakeEventQueue(events=[run_finished_event], unreliable_first_empty=False)
    process = _FakeProcess(alive_checks=1)  # alive for one iteration, then dead
    runlogger = _RecordingRunLogger()

    abort_calls = []
    consumed = list(execution._consume_events(
        event_queue=queue,
        run_process=process,
        runlogger=runlogger,
        pipeline_path=['test'],
        notify_all=runlogger.handle_event,
        ensure_closed_run_on_abort=lambda: abort_calls.append(True)))

    assert run_finished_event in consumed
    assert abort_calls == []


def test_aborted_run_triggers_abort_cleanup():
    """
    The executor process died without emitting RunFinished (a genuine crash/abort).
    The consumption loop must run the abort cleanup so the still-open run gets
    closed as failed.
    """
    from mara_pipelines import execution

    queue = _FakeEventQueue(events=[], unreliable_first_empty=False)
    process = _FakeProcess(alive_checks=0)  # already dead, nothing emitted
    runlogger = _RecordingRunLogger()

    abort_calls = []
    consumed = list(execution._consume_events(
        event_queue=queue,
        run_process=process,
        runlogger=runlogger,
        pipeline_path=['test'],
        notify_all=runlogger.handle_event,
        ensure_closed_run_on_abort=lambda: abort_calls.append(True)))

    assert consumed == []
    assert abort_calls == [True]
