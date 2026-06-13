"""Tests for ParallelReadFile / _ParallelRead empty-input handling and chunking behavior."""

import pathlib
from unittest.mock import patch, MagicMock

import pytest

from mara_pipelines.parallel_tasks.files import ParallelReadFile, ReadMode
from mara_pipelines.commands.files import Compression
from mara_pipelines import pipelines


def _make_parent_pipeline(base_path: pathlib.Path) -> pipelines.Pipeline:
    """Create a minimal parent pipeline with a known base_path."""
    return pipelines.Pipeline(
        id='test_parent',
        description='Test parent pipeline',
        base_path=base_path,
    )


def _make_task(
    tmp_path: pathlib.Path,
    read_mode=ReadMode.ALL,
    file_dependencies=None,
    commands_after=None,
    file_pattern: str = '*.csv',
) -> ParallelReadFile:
    """Create a ParallelReadFile attached to a parent pipeline rooted at tmp_path."""
    parent = _make_parent_pipeline(tmp_path)
    task = ParallelReadFile(
        id='test_read',
        description='Test parallel read',
        file_pattern=file_pattern,
        read_mode=read_mode,
        compression=Compression.NONE,
        target_table='test_table',
        file_dependencies=file_dependencies,
        commands_after=commands_after,
    )
    parent.add(task)
    return task


def _launch_sub_pipeline(task: ParallelReadFile) -> pipelines.Pipeline:
    """Call launch() to build the sub_pipeline (as the framework would)."""
    return task.launch()


# ---------------------------------------------------------------------------
# Empty-input tests
# ---------------------------------------------------------------------------


class TestEmptyInput:
    """When glob matches no files, the task must skip gracefully."""

    @patch('mara_pipelines.parallel_tasks.files._processed_files.already_processed_files',
           return_value={})
    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.update')
    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.is_modified',
           return_value=False)
    def test_no_files_no_file_dependencies_no_crash(
        self, mock_is_modified, mock_fd_update, mock_already_processed, tmp_path
    ):
        """No matched files + no file_dependencies → graceful skip, no side-effects."""
        task = _make_task(tmp_path, read_mode=ReadMode.ONLY_NEW)
        sub_pipeline = _launch_sub_pipeline(task)

        # Only the 'after' node (from launch) should exist; no chunk tasks added
        non_infra_nodes = [
            nid for nid in sub_pipeline.nodes if nid not in ('before', 'after')
        ]
        assert non_infra_nodes == []
        mock_fd_update.assert_not_called()

    @patch('mara_pipelines.parallel_tasks.files._processed_files.already_processed_files',
           return_value={})
    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.update')
    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.is_modified',
           return_value=False)
    def test_no_files_updates_file_dependencies_when_present(
        self, mock_is_modified, mock_fd_update, mock_already_processed, tmp_path
    ):
        """
        No matched files + file_dependencies present → file_dependencies.update()
        MUST be called even though there are no files to read.

        This is the core bug fix: previously the early `return` skipped the update,
        causing every subsequent run to see dependencies as "modified" and re-scan
        all files unnecessarily.
        """
        task = _make_task(
            tmp_path,
            read_mode=ReadMode.ONLY_NEW,
            file_dependencies=['dep.csv'],
        )
        sub_pipeline = _launch_sub_pipeline(task)

        mock_fd_update.assert_called_once()

    @patch('mara_pipelines.parallel_tasks.files._processed_files.already_processed_files',
           return_value={})
    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.update')
    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.is_modified',
           return_value=False)
    def test_no_files_with_commands_after_no_attribute_error(
        self, mock_is_modified, mock_fd_update, mock_already_processed, tmp_path
    ):
        """
        No matched files + commands_after set → must not raise AttributeError
        on sub_pipeline.final_node.
        """
        from mara_pipelines.commands.python import RunFunction

        task = _make_task(
            tmp_path,
            read_mode=ReadMode.ONLY_NEW,
            file_dependencies=['dep.csv'],
            commands_after=[RunFunction(function=lambda: True)],
        )
        # Should not raise
        sub_pipeline = _launch_sub_pipeline(task)
        mock_fd_update.assert_called_once()

    @patch('mara_pipelines.parallel_tasks.files._processed_files.already_processed_files',
           return_value={'a.csv': None, 'b.csv': None})
    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.update')
    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.is_modified',
           return_value=False)
    @patch('mara_pipelines.parallel_tasks.files.config.data_dir', autospec=True)
    def test_all_files_already_processed_triggers_skip(
        self, mock_data_dir, mock_is_modified, mock_fd_update, mock_already_processed,
        tmp_path
    ):
        """
        Files exist on disk but all are already processed → skip with
        file_dependencies updated.
        """
        mock_data_dir.return_value = str(tmp_path)
        # Create real files so glob finds them
        (tmp_path / 'a.csv').write_text('col1\n1\n')
        (tmp_path / 'b.csv').write_text('col1\n2\n')

        task = _make_task(
            tmp_path,
            read_mode=ReadMode.ONLY_NEW,
            file_dependencies=['dep.csv'],
        )
        sub_pipeline = _launch_sub_pipeline(task)

        # No chunk tasks should have been added
        chunk_nodes = [
            nid for nid in sub_pipeline.nodes
            if nid not in ('before', 'after', 'update_file_dependencies')
        ]
        assert chunk_nodes == []
        # file_dependencies must still be updated
        mock_fd_update.assert_called_once()

    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.update')
    def test_no_files_read_mode_all_skips_update(
        self, mock_fd_update, tmp_path
    ):
        """
        ReadMode.ALL should never touch file_dependencies, even if they are set
        (they shouldn't normally be, but guard against it).
        """
        task = _make_task(
            tmp_path,
            read_mode=ReadMode.ALL,
            file_dependencies=['dep.csv'],
        )
        sub_pipeline = _launch_sub_pipeline(task)
        mock_fd_update.assert_not_called()


# ---------------------------------------------------------------------------
# Normal chunking tests
# ---------------------------------------------------------------------------


class TestChunkingBehavior:
    """When files are present, they should be split into parallel chunk tasks."""

    @patch('mara_pipelines.parallel_tasks.files.config.data_dir', autospec=True)
    def test_single_file_creates_one_task(self, mock_data_dir, tmp_path):
        mock_data_dir.return_value = str(tmp_path)
        (tmp_path / 'only.csv').write_text('col1\n1\n')

        task = _make_task(tmp_path, read_mode=ReadMode.ALL)
        sub_pipeline = _launch_sub_pipeline(task)

        chunk_nodes = [
            nid for nid in sub_pipeline.nodes if nid not in ('before', 'after')
        ]
        assert len(chunk_nodes) == 1

    @patch('mara_pipelines.parallel_tasks.files.config.max_number_of_parallel_tasks',
           return_value=2)
    @patch('mara_pipelines.parallel_tasks.files._processed_files.already_processed_files',
           return_value={})
    @patch('mara_pipelines.parallel_tasks.files.config.data_dir', autospec=True)
    def test_multiple_files_are_chunked(
        self, mock_data_dir, mock_already_processed, mock_max_par, tmp_path
    ):
        """
        8 files with max_parallel=2 → chunk_size = ceil(8 / (2*2)) = 2
        → 4 chunk tasks of 2 files each.
        """
        mock_data_dir.return_value = str(tmp_path)
        for i in range(8):
            (tmp_path / f'file{i}.csv').write_text(f'col1\n{i}\n')

        task = _make_task(tmp_path, read_mode=ReadMode.ALL)
        sub_pipeline = _launch_sub_pipeline(task)

        chunk_nodes = [
            nid for nid in sub_pipeline.nodes if nid not in ('before', 'after')
        ]
        assert len(chunk_nodes) == 4
        # Each chunk task should contain 2 read commands (one per file)
        for nid in chunk_nodes:
            node = sub_pipeline.nodes[nid]
            assert len(node.commands) == 2

    @patch('mara_pipelines.parallel_tasks.files.config.max_number_of_parallel_tasks',
           return_value=4)
    @patch('mara_pipelines.parallel_tasks.files._processed_files.already_processed_files',
           return_value={})
    @patch('mara_pipelines.parallel_tasks.files.config.data_dir', autospec=True)
    def test_fewer_files_than_parallel_slots(
        self, mock_data_dir, mock_already_processed, mock_max_par, tmp_path
    ):
        """
        3 files with max_parallel=4 → chunk_size = ceil(3 / (2*4)) = 1
        → 3 chunk tasks of 1 file each.
        """
        mock_data_dir.return_value = str(tmp_path)
        for i in range(3):
            (tmp_path / f'f{i}.csv').write_text(f'col1\n{i}\n')

        task = _make_task(tmp_path, read_mode=ReadMode.ALL)
        sub_pipeline = _launch_sub_pipeline(task)

        chunk_nodes = [
            nid for nid in sub_pipeline.nodes if nid not in ('before', 'after')
        ]
        assert len(chunk_nodes) == 3

    @patch('mara_pipelines.parallel_tasks.files._processed_files.already_processed_files',
           return_value={})
    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.update')
    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.is_modified',
           return_value=False)
    @patch('mara_pipelines.parallel_tasks.files.config.data_dir', autospec=True)
    def test_file_dependencies_task_added_when_no_final_node(
        self, mock_data_dir, mock_is_modified, mock_fd_update, mock_already_processed,
        tmp_path
    ):
        """
        When files exist and file_dependencies is set but commands_after is NOT
        (so final_node is None), a dedicated update_file_dependencies task must
        be added to the sub_pipeline instead of crashing with AttributeError.
        """
        mock_data_dir.return_value = str(tmp_path)
        for i in range(3):
            (tmp_path / f'f{i}.csv').write_text(f'col1\n{i}\n')

        task = _make_task(
            tmp_path,
            read_mode=ReadMode.ONLY_NEW,
            file_dependencies=['dep.csv'],
            # No commands_after → final_node will be None
        )
        sub_pipeline = _launch_sub_pipeline(task)

        assert 'update_file_dependencies' in sub_pipeline.nodes

    @patch('mara_pipelines.parallel_tasks.files._processed_files.already_processed_files',
           return_value={})
    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.update')
    @patch('mara_pipelines.parallel_tasks.files._file_dependencies.is_modified',
           return_value=False)
    @patch('mara_pipelines.parallel_tasks.files.config.data_dir', autospec=True)
    def test_file_dependencies_appended_to_final_node_when_present(
        self, mock_data_dir, mock_is_modified, mock_fd_update, mock_already_processed,
        tmp_path
    ):
        """
        When files exist, file_dependencies is set, AND commands_after is provided,
        the update function should be appended to the final_node's commands
        (no separate task created).
        """
        from mara_pipelines.commands.python import RunFunction

        mock_data_dir.return_value = str(tmp_path)
        for i in range(3):
            (tmp_path / f'f{i}.csv').write_text(f'col1\n{i}\n')

        task = _make_task(
            tmp_path,
            read_mode=ReadMode.ONLY_NEW,
            file_dependencies=['dep.csv'],
            commands_after=[RunFunction(function=lambda: True)],
        )
        sub_pipeline = _launch_sub_pipeline(task)

        # The update should be appended to the 'after' (final) node,
        # NOT added as a separate task.
        assert 'update_file_dependencies' not in sub_pipeline.nodes
        # The 'after' node should have 2 commands: the original + the update
        after_node = sub_pipeline.nodes['after']
        assert len(after_node.commands) == 2
