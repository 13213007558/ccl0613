"""
Regression tests for the task-process cleanup path in `mara_pipelines.execution`.

When the run stream is closed or the parent process exits, the executor must terminate its
running task processes. The cleanup path (`ensure_task_processes_killed`) does this by calling
`TaskProcess.terminate()`. A typo once named that method `terimate`, so the call raised
`AttributeError` (silently swallowed) and the underlying task processes were left running.

These tests run a real forked task process -- no 'mara' database required -- and assert that
`TaskProcess.terminate()` actually reaches and kills the underlying OS process.
"""
import multiprocessing
import time

from mara_pipelines.commands.python import RunFunction
from mara_pipelines.execution import TaskProcess
from mara_pipelines.pipelines import Task


def _wait_until(predicate, timeout: float) -> bool:
    """Polls `predicate` until it is truthy or `timeout` seconds elapse."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def test_terminate_kills_underlying_process():
    """`TaskProcess.terminate()` must terminate the real subprocess running the task."""
    multiprocessing_context = multiprocessing.get_context('fork')
    event_queue = multiprocessing_context.Queue()

    # a task that runs long enough for the test to terminate it mid-run
    task = Task(
        id='sleeping_task',
        description='Sleeps long enough that the test can terminate it mid-run',
        commands=[RunFunction(function=lambda: time.sleep(30))])

    task_process = TaskProcess(task, event_queue, multiprocessing_context)
    task_process.start()
    try:
        # the task process must actually be running before we try to kill it
        assert _wait_until(task_process.is_alive, timeout=5), 'task process did not start'

        # this is exactly the call the executor's cleanup path makes on shutdown / SIGTERM
        task_process.terminate()

        # cleanup must reach the underlying process and stop it
        assert _wait_until(lambda: not task_process.is_alive(), timeout=10), \
            'task process was not terminated by TaskProcess.terminate()'
    finally:
        # never leak the subprocess, even if the assertions above fail
        if task_process.is_alive():
            task_process.kill()
        task_process.join(timeout=5)
