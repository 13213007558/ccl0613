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
    When a yield-style command generator raises partway through, Task.commands
    must not cache the half-built command list. The next access should retry the
    generator from scratch and, once it succeeds, return the complete list.
    """
    state = {'attempts': 0}

    def python_noop():
        pass

    def flaky_generator() -> List:
        state['attempts'] += 1
        yield RunFunction(function=python_noop)
        yield RunFunction(function=python_noop)
        if state['attempts'] == 1:
            # fail only on the first attempt, after some commands were yielded
            raise RuntimeError('boom')
        yield RunFunction(function=python_noop)

    task = Task(
        id='flaky_generator_commands',
        description="Unit test test_dynamic_commands_not_cached_on_generator_failure",
        commands=flaky_generator)

    # first access fails mid-generation
    with pytest.raises(RuntimeError, match='boom'):
        _ = task.commands

    # no half-built list may be left cached
    assert task._commands is None

    # second access retries the generator and returns the full list
    commands = task.commands
    assert len(commands) == 3
    assert state['attempts'] == 2
    assert all(command.parent is task for command in commands)

    # the successful result is cached: the generator is not run again
    assert task.commands is commands
    assert state['attempts'] == 2


def test_dynamic_commands_not_cached_when_callable_raises():
    """
    When the command callable raises before returning a list, Task.commands must
    not cache an empty list. The next access should retry and return the result.
    """
    state = {'attempts': 0}

    def python_noop():
        pass

    def flaky_callable() -> List:
        state['attempts'] += 1
        if state['attempts'] == 1:
            raise RuntimeError('boom')
        return [RunFunction(function=python_noop)]

    task = Task(
        id='flaky_callable_commands',
        description="Unit test test_dynamic_commands_not_cached_when_callable_raises",
        commands=flaky_callable)

    with pytest.raises(RuntimeError, match='boom'):
        _ = task.commands

    assert task._commands is None

    commands = task.commands
    assert len(commands) == 1
    assert state['attempts'] == 2
