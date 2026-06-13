"""Tests for mara_pipelines.parallel_tasks.files.ParallelReadFile.

These tests focus on the construction of the sub-pipeline in `add_parallel_tasks`:
the empty-input handling (gracefully skip without touching incremental state) and
the normal sharding of files into parallel chunk tasks. They build the pipeline only
and never execute it, so no 'mara' database is required - the incremental-processing
helpers that would hit the database are monkeypatched where relevant.
"""

import pytest

import mara_pipelines.config as config
from mara_pipelines.commands.files import Compression, ReadFile
from mara_pipelines.commands.python import RunFunction
from mara_pipelines.incremental_processing import file_dependencies, processed_files
from mara_pipelines.parallel_tasks.files import ParallelReadFile, ReadMode
from mara_pipelines.pipelines import Pipeline


def _make_parallel_read_file(**kwargs) -> ParallelReadFile:
    defaults = dict(
        id='read_files',
        description='reads files in parallel',
        file_pattern='*.csv',
        read_mode=ReadMode.ALL,
        compression=Compression.NONE,
        target_table='some_table')
    defaults.update(kwargs)
    task = ParallelReadFile(**defaults)
    # attach to a parent pipeline so that node.path() and parent.base_path() resolve
    Pipeline(id='parent', description='parent pipeline').add(task)
    return task


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """Point the pipeline data directory at an empty temp directory and pin parallelism."""
    monkeypatch.setattr(config, 'data_dir', lambda: str(tmp_path))
    monkeypatch.setattr(config, 'max_number_of_parallel_tasks', lambda: 1)
    return tmp_path


def test_no_files_skips_gracefully(data_dir):
    """With no matching files the sub-pipeline gets no chunk tasks (and does not raise)."""
    task = _make_parallel_read_file(read_mode=ReadMode.ALL)

    sub_pipeline = task.launch()

    assert sub_pipeline.nodes == {}


def test_no_files_does_not_update_incremental_state(data_dir, monkeypatch):
    """With no files, the file-dependency state must not be updated, even with deps configured."""
    monkeypatch.setattr(processed_files, 'already_processed_files', lambda node_path: {})
    monkeypatch.setattr(file_dependencies, 'is_modified', lambda *args, **kwargs: False)

    update_calls = []
    monkeypatch.setattr(file_dependencies, 'update',
                        lambda *args, **kwargs: update_calls.append(args))

    task = _make_parallel_read_file(read_mode=ReadMode.ONLY_NEW,
                                    file_dependencies=['dependency.sql'])

    sub_pipeline = task.launch()

    # nothing to read -> no tasks, no final node, and crucially no scheduled dependency update
    assert sub_pipeline.nodes == {}
    assert sub_pipeline.final_node is None
    assert update_calls == []


def test_files_are_split_into_chunks(data_dir):
    """Matching files are sharded into parallel chunk tasks, each reading its slice."""
    for name in ['a.csv', 'b.csv', 'c.csv', 'd.csv']:
        (data_dir / name).write_text('content')

    task = _make_parallel_read_file(read_mode=ReadMode.ALL)

    sub_pipeline = task.launch()

    # chunk_size = ceil(4 / (2 * 1)) = 2  ->  two chunk tasks of two files each
    assert sorted(sub_pipeline.nodes.keys()) == ['0', '1']

    read_commands = []
    for node in sub_pipeline.nodes.values():
        assert all(isinstance(command, ReadFile) for command in node.commands)
        read_commands.extend(node.commands)

    # every file is read exactly once across the chunks
    assert sorted(command.file_name for command in read_commands) == ['a.csv', 'b.csv', 'c.csv', 'd.csv']


def test_dependency_update_scheduled_without_commands_after(data_dir, monkeypatch):
    """Files + file_dependencies but no commands_after must schedule the update, not crash.

    Regression test: previously this raised AttributeError because there was no final
    node to append the update command to.
    """
    for name in ['a.csv', 'b.csv']:
        (data_dir / name).write_text('content')
    monkeypatch.setattr(processed_files, 'already_processed_files', lambda node_path: {})
    monkeypatch.setattr(file_dependencies, 'is_modified', lambda *args, **kwargs: False)

    task = _make_parallel_read_file(read_mode=ReadMode.ONLY_NEW,
                                    file_dependencies=['dependency.sql'])

    sub_pipeline = task.launch()

    # a dedicated final node is created to run the dependency update after the reads
    assert sub_pipeline.final_node is not None
    assert sub_pipeline.final_node.id == 'update_file_dependencies'
    assert [type(command) for command in sub_pipeline.final_node.commands] == [RunFunction]
    # the update runs after the chunk tasks
    assert sub_pipeline.final_node.upstreams
