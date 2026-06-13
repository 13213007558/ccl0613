"""Tests for CLI argument parsing: --path, --nodes, --with_upstreams"""

import pytest
from unittest.mock import patch, MagicMock
from click.testing import CliRunner

from mara_app.monkey_patch import patch as mara_patch

import mara_db.config
mara_patch(mara_db.config.databases)(lambda: {})


# ---------------------------------------------------------------------------
# Unit tests for _parse_csv_arg helper
# ---------------------------------------------------------------------------

class TestParseCsvArg:
    """Verify the helper normalizes common user-input edge cases."""

    def test_none(self):
        from mara_pipelines.cli import _parse_csv_arg
        assert _parse_csv_arg(None) == []

    def test_empty_string(self):
        from mara_pipelines.cli import _parse_csv_arg
        assert _parse_csv_arg('') == []

    def test_single_value(self):
        from mara_pipelines.cli import _parse_csv_arg
        assert _parse_csv_arg('demo') == ['demo']

    def test_comma_separated(self):
        from mara_pipelines.cli import _parse_csv_arg
        assert _parse_csv_arg('a,b,c') == ['a', 'b', 'c']

    def test_spaces_after_commas(self):
        from mara_pipelines.cli import _parse_csv_arg
        assert _parse_csv_arg('a, b, c') == ['a', 'b', 'c']

    def test_leading_trailing_spaces(self):
        from mara_pipelines.cli import _parse_csv_arg
        assert _parse_csv_arg(' a , b , c ') == ['a', 'b', 'c']

    def test_duplicate_commas(self):
        from mara_pipelines.cli import _parse_csv_arg
        assert _parse_csv_arg('a,,b') == ['a', 'b']

    def test_leading_trailing_commas(self):
        from mara_pipelines.cli import _parse_csv_arg
        assert _parse_csv_arg(',a,b,') == ['a', 'b']

    def test_whitespace_only_segments(self):
        from mara_pipelines.cli import _parse_csv_arg
        assert _parse_csv_arg('a, ,b') == ['a', 'b']

    def test_all_empty_segments(self):
        from mara_pipelines.cli import _parse_csv_arg
        assert _parse_csv_arg(',, ,') == []

    def test_combined_edge_cases(self):
        from mara_pipelines.cli import _parse_csv_arg
        assert _parse_csv_arg(' , demo ,, sub_pipeline , ') == ['demo', 'sub_pipeline']


# ---------------------------------------------------------------------------
# CLI ``run`` command integration tests
# ---------------------------------------------------------------------------

class TestRunCommand:
    """Test the click ``run`` command's argument handling end-to-end."""

    @pytest.fixture(autouse=True)
    def _setup_root_pipeline(self):
        """
        Patch config.root_pipeline to return a known pipeline tree:

        root
        ├── task_a
        ├── task_b  (depends on task_a)
        └── sub
            ├── sub_task_1
            └── sub_task_2  (depends on sub_task_1)
        """
        from mara_pipelines.pipelines import Pipeline, Task
        from mara_pipelines.commands.python import RunFunction

        root = Pipeline(id='root', description='root pipeline')
        root.add(Task(id='task_a', description='a',
                       commands=[RunFunction(function=lambda: True)]))
        root.add(Task(id='task_b', description='b',
                       commands=[RunFunction(function=lambda: True)]),
                 upstreams=['task_a'])

        sub = Pipeline(id='sub', description='sub pipeline')
        sub.add(Task(id='sub_task_1', description='1',
                      commands=[RunFunction(function=lambda: True)]))
        sub.add(Task(id='sub_task_2', description='2',
                      commands=[RunFunction(function=lambda: True)]),
                upstreams=['sub_task_1'])
        root.add(sub, upstreams=['task_b'])

        self.root = root
        self.sub = sub
        self._patcher = patch('mara_pipelines.config.root_pipeline', return_value=root)
        self._patcher.start()
        yield
        self._patcher.stop()

    def _invoke(self, *args):
        from mara_pipelines.cli import mara_pipelines
        runner = CliRunner()
        return runner.invoke(mara_pipelines, ['run'] + list(args))

    # -- --path resolution --------------------------------------------------

    def test_empty_path_resolves_to_root(self):
        """--path '' (default) should resolve to root pipeline."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke('--path', '')
            assert result.exit_code == 0, result.output
            call_args = mock_run.call_args
            assert call_args[0][0].id == 'root'

    def test_none_default_path_resolves_to_root(self):
        """Omitting --path entirely (default '') should resolve to root."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke()
            assert result.exit_code == 0, result.output
            assert mock_run.call_args[0][0].id == 'root'

    def test_path_with_spaces_resolves(self):
        """--path 'sub' with leading/trailing whitespace should find the sub pipeline."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke('--path', ' sub ')
            assert result.exit_code == 0, result.output
            assert mock_run.call_args[0][0].id == 'sub'

    def test_path_duplicate_commas_resolves(self):
        """--path 'sub,,' (trailing duplicate commas) should still resolve."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke('--path', 'sub,,')
            assert result.exit_code == 0, result.output
            assert mock_run.call_args[0][0].id == 'sub'

    def test_nonexistent_path_fails(self):
        """--path with unknown id should exit with error."""
        result = self._invoke('--path', 'does_not_exist')
        assert result.exit_code != 0

    # -- --nodes selection --------------------------------------------------

    def test_nodes_basic(self):
        """--nodes 'task_a' selects only task_a."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke('--path', '', '--nodes', 'task_a')
            assert result.exit_code == 0, result.output
            nodes_arg = mock_run.call_args[0][1]
            assert nodes_arg is not None
            assert {n.id for n in nodes_arg} == {'task_a'}

    def test_nodes_with_spaces(self):
        """--nodes 'task_a, task_b' should resolve both nodes."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke('--path', '', '--nodes', 'task_a, task_b')
            assert result.exit_code == 0, result.output
            nodes_arg = mock_run.call_args[0][1]
            assert {n.id for n in nodes_arg} == {'task_a', 'task_b'}

    def test_nodes_duplicate_commas(self):
        """--nodes 'task_a,,task_b' should resolve both nodes."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke('--path', '', '--nodes', 'task_a,,task_b')
            assert result.exit_code == 0, result.output
            nodes_arg = mock_run.call_args[0][1]
            assert {n.id for n in nodes_arg} == {'task_a', 'task_b'}

    def test_nodes_duplicate_ids_deduped(self):
        """--nodes 'task_a,task_a' should yield a single node."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke('--path', '', '--nodes', 'task_a,task_a')
            assert result.exit_code == 0, result.output
            nodes_arg = mock_run.call_args[0][1]
            assert {n.id for n in nodes_arg} == {'task_a'}

    def test_nodes_nonexistent_fails(self):
        """--nodes with unknown id should exit with error."""
        result = self._invoke('--path', '', '--nodes', 'no_such_node')
        assert result.exit_code != 0

    def test_no_nodes_passes_none(self):
        """When --nodes is omitted, run_pipeline should receive nodes=None."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke('--path', '')
            assert result.exit_code == 0, result.output
            nodes_arg = mock_run.call_args[0][1]
            assert nodes_arg is None

    # -- --with_upstreams passthrough ---------------------------------------

    def test_with_upstreams_false_by_default(self):
        """with_upstreams should be False when the flag is omitted."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke('--path', '', '--nodes', 'task_b')
            assert result.exit_code == 0, result.output
            assert mock_run.call_args[0][2] is False

    def test_with_upstreams_true_when_flag_set(self):
        """--with_upstreams should pass True to run_pipeline."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke('--path', '', '--nodes', 'task_b', '--with_upstreams')
            assert result.exit_code == 0, result.output
            assert mock_run.call_args[0][2] is True

    def test_with_upstreams_passed_even_without_nodes(self):
        """--with_upstreams is forwarded even when no --nodes given (harmless)."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke('--path', '', '--with_upstreams')
            assert result.exit_code == 0, result.output
            assert mock_run.call_args[0][2] is True
            # nodes should be None when not specified
            assert mock_run.call_args[0][1] is None

    def test_nodes_in_sub_pipeline_with_spaces(self):
        """--path 'sub' --nodes 'sub_task_1, sub_task_2' should work with spaces."""
        with patch('mara_pipelines.cli.run_pipeline', return_value=True) as mock_run:
            result = self._invoke('--path', 'sub',
                                  '--nodes', 'sub_task_1, sub_task_2')
            assert result.exit_code == 0, result.output
            pipeline_arg = mock_run.call_args[0][0]
            nodes_arg = mock_run.call_args[0][1]
            assert pipeline_arg.id == 'sub'
            assert {n.id for n in nodes_arg} == {'sub_task_1', 'sub_task_2'}
