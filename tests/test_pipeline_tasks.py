import pytest
from typing import List

from mara_pipelines.pipelines import Task
from mara_pipelines.commands.python import RunFunction

class _PythonFuncTestResult:
    has_run = False


def test_run_task():
    """
    A simple test executing a task.
    """
    test_result = _PythonFuncTestResult()

    def python_test_function(result: _PythonFuncTestResult):
        result.has_run = True  # noqa: F841

    assert not test_result.has_run

    task = Task(
        id='run_task',
        description="Unit test test_run_task",
        commands=[RunFunction(function=python_test_function, args=[test_result])])

    assert not test_result.has_run

    task.run()

    assert test_result.has_run


def test_run_task_dynamic_commands():
    """
    A simple test executing a task with callable commands
    """
    import mara_pipelines.ui.node_page

    test_result = _PythonFuncTestResult()

    def python_test_function(result: _PythonFuncTestResult):
        result.has_run = True  # noqa: F841

    def generate_command_list() -> List:
        yield RunFunction(function=lambda t: python_test_function(t), args=[test_result])

    assert not test_result.has_run

    task = Task(
        id='run_task_dynamic_commands',
        description="Unit test test_run_task_dynamic_commands",
        commands=generate_command_list)

    assert not test_result.has_run

    content = mara_pipelines.ui.node_page.node_content(task)
    assert content

    assert not test_result.has_run

    task.run()

    assert test_result.has_run


def test_dynamic_commands_not_cached_on_generator_failure():
    """
    When a callable generator raises mid-iteration, the partial command list
    must NOT be cached.  ``_commands`` should stay ``None`` so that the next
    access re-invokes the generator.
    """

    def failing_generator():
        yield RunFunction(function=lambda: None)
        yield RunFunction(function=lambda: None)
        raise RuntimeError("generator blew up after yielding two commands")

    task = Task(
        id='gen_fail_task',
        description="Test that partial commands are not cached on failure",
        commands=failing_generator,
    )

    # First access: the generator raises.
    with pytest.raises(RuntimeError, match="generator blew up"):
        _ = task.commands

    # _commands must still be None – no half-built list left behind.
    assert task._commands is None


def test_dynamic_commands_retry_after_generator_failure():
    """
    After a generator failure, the next access should re-invoke the generator
    rather than returning a stale partial list.
    """
    call_count = 0

    def sometimes_failing_generator():
        nonlocal call_count
        call_count += 1
        yield RunFunction(function=lambda: None)
        if call_count == 1:
            raise RuntimeError("first attempt fails")
        # second call succeeds and yields a second command as proof
        yield RunFunction(function=lambda: None)

    task = Task(
        id='retry_gen_task',
        description="Test retry after generator failure",
        commands=sometimes_failing_generator,
    )

    # First access raises.
    with pytest.raises(RuntimeError, match="first attempt fails"):
        _ = task.commands

    # Second access should re-invoke the generator and succeed.
    commands = task.commands
    assert len(commands) == 2
    assert call_count == 2

    # The result is now cached – a third access does NOT call the generator again.
    commands_again = task.commands
    assert commands_again is commands
    assert call_count == 2


def test_dynamic_commands_cached_on_success():
    """
    A successful generator call should be cached so that the generator is only
    invoked once, even across multiple accesses to ``task.commands``.
    """
    call_count = 0

    def counting_generator():
        nonlocal call_count
        call_count += 1
        yield RunFunction(function=lambda: None)
        yield RunFunction(function=lambda: None)

    task = Task(
        id='cache_ok_task',
        description="Test that successful generation is cached",
        commands=counting_generator,
    )

    first = task.commands
    second = task.commands

    assert first is second
    assert call_count == 1
    assert len(first) == 2
