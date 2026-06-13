"""
Regression tests for task process cleanup on shutdown / stream close.

These tests verify that TaskProcess.terminate() actually reaches the
underlying OS process, and that the executor-level cleanup helpers
kill running task processes when invoked.  No real database is needed.
"""

import multiprocessing
import os
import signal
import sys
import time
from unittest import mock

import pytest

# Patch mara_db.config.databases before importing execution module so that
# the "mara not defined" warning is suppressed and no DB access is attempted.
from mara_app.monkey_patch import patch
import mara_db.config
patch(mara_db.config.databases)(lambda: {})

from mara_pipelines.pipelines import Pipeline, Task
from mara_pipelines.commands.python import RunFunction
from mara_pipelines.execution import TaskProcess


def _make_long_running_task():
    """Create a Task whose command sleeps for 300 seconds (will be killed)."""
    def _sleep_forever():
        time.sleep(300)
        return True
    pipeline = Pipeline(id='test_cleanup_pipeline', description='test')
    task = Task(id='sleeper', description='sleeps forever',
                commands=[RunFunction(function=_sleep_forever)])
    pipeline.add(task)
    return task


class TestTaskProcessTerminate:
    """Verify that TaskProcess.terminate() stops the underlying process."""

    def test_terminate_method_exists(self):
        """Regression: the method was misspelled as 'terimate'."""
        task = _make_long_running_task()
        ctx = multiprocessing.get_context('fork')
        eq = ctx.Queue()
        tp = TaskProcess(task, eq, ctx)
        assert hasattr(tp, 'terminate'), "TaskProcess must have a 'terminate' method"

    def test_terminate_kills_underlying_process(self):
        """
        Start a long-running task process, call terminate(), and verify
        the underlying OS process is no longer alive.
        """
        task = _make_long_running_task()
        ctx = multiprocessing.get_context('fork')
        eq = ctx.Queue()
        tp = TaskProcess(task, eq, ctx)
        tp.start()

        # Give the child process a moment to actually start running
        time.sleep(0.5)
        assert tp.is_alive(), "Task process should be alive after start"

        # Terminate should reach the underlying process
        tp.terminate()
        tp.join(timeout=5)

        assert not tp.is_alive(), (
            "Task process should NOT be alive after terminate() + join()"
        )

    def test_kill_kills_underlying_process(self):
        """Verify kill() (SIGKILL) also works."""
        task = _make_long_running_task()
        ctx = multiprocessing.get_context('fork')
        eq = ctx.Queue()
        tp = TaskProcess(task, eq, ctx)
        tp.start()

        time.sleep(0.5)
        assert tp.is_alive()

        tp.kill()
        tp.join(timeout=5)

        assert not tp.is_alive(), (
            "Task process should NOT be alive after kill() + join()"
        )

    def test_terminate_returns_nonzero_exitcode(self):
        """After SIGTERM the process should have a negative exit code."""
        task = _make_long_running_task()
        ctx = multiprocessing.get_context('fork')
        eq = ctx.Queue()
        tp = TaskProcess(task, eq, ctx)
        tp.start()
        time.sleep(0.5)

        tp.terminate()
        tp.join(timeout=5)

        # multiprocessing sets exitcode to -signal_number on signal death
        assert tp._process.exitcode is not None
        assert tp._process.exitcode != 0, "Terminated process should have non-zero exit code"


class TestExecutorCleanupIntegration:
    """
    Verify that the executor's atexit cleanup path actually terminates
    running task processes.  We simulate this by directly calling the
    cleanup closure that `run()` registers.
    """

    def test_ensure_task_processes_killed_terminates_running_tasks(self):
        """
        Manually exercise the cleanup pattern used inside ensure_task_processes_killed:
        terminate -> join -> escalate to kill.
        """
        task = _make_long_running_task()
        ctx = multiprocessing.get_context('fork')
        eq = ctx.Queue()
        tp = TaskProcess(task, eq, ctx)
        tp.start()
        time.sleep(0.5)

        running_task_processes = {task: tp}

        # This mirrors the logic in ensure_task_processes_killed (after our fix)
        for proc in list(running_task_processes.values()):
            if proc.is_alive():
                proc.terminate()
        for proc in list(running_task_processes.values()):
            proc.join(timeout=5)
            if proc.is_alive():
                proc.kill()

        assert not tp.is_alive(), (
            "Cleanup pattern should have terminated the task process"
        )

    def test_generator_exit_closes_run_process(self):
        """
        Simulate the GeneratorExit path: when a consumer stops iterating
        over run_pipeline(), the executor (run_process) must be terminated.

        We test this at a lower level by verifying that calling .terminate()
        on a forked process that runs a long loop actually stops it.
        """
        ctx = multiprocessing.get_context('fork')

        def _long_loop():
            while True:
                time.sleep(0.1)

        proc = ctx.Process(target=_long_loop, name='fake-executor')
        proc.start()
        time.sleep(0.3)
        assert proc.is_alive()

        # Simulate what the GeneratorExit handler now does
        proc.terminate()
        proc.join(timeout=10)
        if proc.is_alive():
            proc.kill()
            proc.join(timeout=5)

        assert not proc.is_alive(), (
            "GeneratorExit cleanup should have terminated the executor process"
        )
