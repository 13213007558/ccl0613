"""
Tests for shell command generation in commands/files.py.

These tests verify that file paths containing special characters
(spaces, single quotes, double quotes, dollar signs, backticks, etc.)
are properly quoted in the generated shell commands, preventing
shell injection and broken commands.

No real database is needed -- mara_db.shell functions and config
are mocked.
"""

import pathlib
import shlex
import sys
from unittest import mock

import pytest

from mara_pipelines.commands.files import (
    Compression,
    ReadFile,
    ReadScriptOutput,
    WriteFile,
)
from mara_pipelines.pipelines import Pipeline, Task


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# A fake data_dir whose path itself contains tricky characters.
_WEIRD_DATA_DIR = "/tmp/data dir with spaces"

# Filenames that are problematic for naive shell quoting.
_WEIRD_FILE_NAMES = [
    "file with spaces.csv",
    "file'with'quotes.csv",
    'file"with"doublequotes.csv',
    "file$with$dollar.csv",
    "file`with`backtick.csv",
    "file with all ' \" $ ` nasty.csv",
]

# A simple base_path used for pipeline-relative paths (mapper scripts, etc.)
_BASE_PATH = pathlib.Path("/tmp/pipeline base")


def _make_pipeline_with_command(command):
    """Wrap *command* in a Pipeline > Task hierarchy so parent look-ups work."""
    pipeline = Pipeline(
        id="test_pipeline",
        description="test",
        base_path=_BASE_PATH,
    )
    pipeline.add(
        Task(id="test_task", description="test", commands=[command])
    )
    return pipeline


def _assert_path_properly_quoted(shell_cmd: str, expected_path: str):
    """Assert that *expected_path* appears in *shell_cmd* safely quoted.

    We use ``shlex.split`` on the relevant token to verify that the shell
    would see exactly *expected_path* after parsing.  A simpler (and
    sufficient) check: the literal ``shlex.quote(expected_path)`` must
    appear in the command string.
    """
    quoted = shlex.quote(expected_path)
    assert quoted in shell_cmd, (
        f"Expected {quoted!r} to appear in shell command:\n{shell_cmd}"
    )


# ---------------------------------------------------------------------------
# Patches applied to every test
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _patch_config_and_db():
    """Mock config + mara_db.shell so we never touch a real database."""
    with mock.patch("mara_pipelines.commands.files.config") as cfg, \
         mock.patch("mara_pipelines.commands.files.mara_db.shell") as db_shell, \
         mock.patch("mara_pipelines.commands.files.mara_db.dbs") as db_dbs:

        cfg.data_dir.return_value = _WEIRD_DATA_DIR
        cfg.default_db_alias.return_value = "testdb"

        # Make db() return a non-BigQuery object by default.
        db_dbs.db.return_value = mock.MagicMock()
        db_dbs.BigQueryDB = type("_FakeBigQueryDB", (), {})

        db_shell.copy_from_stdin_command.return_value = "COPY_CMD"
        db_shell.copy_to_stdout_command.return_value = "COPY_OUT_CMD"
        db_shell.copy_command.return_value = "COPY_CMD"

        yield cfg, db_shell, db_dbs


# ===================================================================
# ReadFile
# ===================================================================

class TestReadFileShellQuoting:
    """ReadFile.shell_command() must safely quote all paths."""

    @pytest.mark.parametrize("file_name", _WEIRD_FILE_NAMES)
    def test_data_path_quoted(self, file_name):
        cmd = ReadFile(
            file_name=file_name,
            compression=Compression.NONE,
            target_table="t",
        )
        _make_pipeline_with_command(cmd)

        shell = cmd.shell_command()
        expected = str(pathlib.Path(_WEIRD_DATA_DIR) / file_name)
        _assert_path_properly_quoted(shell, expected)

    @pytest.mark.parametrize("file_name", _WEIRD_FILE_NAMES)
    def test_mapper_path_quoted(self, file_name):
        cmd = ReadFile(
            file_name="input.csv",
            compression=Compression.NONE,
            target_table="t",
            mapper_script_file_name=file_name,
        )
        _make_pipeline_with_command(cmd)

        shell = cmd.shell_command()
        expected = str(_BASE_PATH / file_name)
        _assert_path_properly_quoted(shell, expected)

    def test_normal_path_still_works(self):
        """A plain file name should still produce a valid command."""
        cmd = ReadFile(
            file_name="clean.csv",
            compression=Compression.NONE,
            target_table="t",
        )
        _make_pipeline_with_command(cmd)

        shell = cmd.shell_command()
        # The path should still be present (possibly single-quoted by shlex)
        assert "clean.csv" in shell
        assert "COPY_CMD" in shell

    @pytest.mark.parametrize("file_name", _WEIRD_FILE_NAMES)
    def test_bigquery_data_path_quoted(self, file_name, _patch_config_and_db):
        """BigQuery branch also needs quoting."""
        _, _, db_dbs = _patch_config_and_db

        # Make db() return a BigQueryDB instance.
        bq_cls = type("BigQueryDB", (), {})
        db_dbs.BigQueryDB = bq_cls
        db_dbs.db.return_value = bq_cls()

        cmd = ReadFile(
            file_name=file_name,
            compression=Compression.NONE,
            target_table="t",
        )
        _make_pipeline_with_command(cmd)

        shell = cmd.shell_command()
        expected = str(pathlib.Path(_WEIRD_DATA_DIR) / file_name)
        _assert_path_properly_quoted(shell, expected)


# ===================================================================
# ReadScriptOutput
# ===================================================================

class TestReadScriptOutputShellQuoting:
    """ReadScriptOutput.shell_command() must safely quote the script path."""

    @pytest.mark.parametrize("file_name", _WEIRD_FILE_NAMES)
    def test_script_path_quoted(self, file_name):
        cmd = ReadScriptOutput(
            file_name=file_name,
            target_table="t",
        )
        _make_pipeline_with_command(cmd)

        shell = cmd.shell_command()
        expected = str(_BASE_PATH / file_name)
        _assert_path_properly_quoted(shell, expected)

    def test_normal_path_still_works(self):
        cmd = ReadScriptOutput(
            file_name="script.py",
            target_table="t",
        )
        _make_pipeline_with_command(cmd)

        shell = cmd.shell_command()
        assert "script.py" in shell
        assert "COPY_CMD" in shell


# ===================================================================
# WriteFile
# ===================================================================

class TestWriteFileShellQuoting:
    """WriteFile.shell_command() must safely quote the destination path."""

    @pytest.mark.parametrize("file_name", _WEIRD_FILE_NAMES)
    def test_dest_path_quoted(self, file_name):
        cmd = WriteFile(
            dest_file_name=file_name,
            sql_statement="SELECT 1",
        )
        _make_pipeline_with_command(cmd)

        shell = cmd.shell_command()
        expected = str(pathlib.Path(_WEIRD_DATA_DIR) / file_name)
        _assert_path_properly_quoted(shell, expected)

    def test_normal_path_still_works(self):
        cmd = WriteFile(
            dest_file_name="output.csv",
            sql_statement="SELECT 1",
        )
        _make_pipeline_with_command(cmd)

        shell = cmd.shell_command()
        assert "output.csv" in shell
        assert "COPY_OUT_CMD" in shell


# ===================================================================
# Regression: ensure generated commands are parseable by shlex
# ===================================================================

class TestShellParseable:
    """The generated command should be parseable (no unbalanced quotes)."""

    @pytest.mark.parametrize("file_name", _WEIRD_FILE_NAMES)
    def test_readfile_command_parseable(self, file_name):
        cmd = ReadFile(
            file_name=file_name,
            compression=Compression.NONE,
            target_table="t",
        )
        _make_pipeline_with_command(cmd)
        shell = cmd.shell_command()

        # Replace line continuations so shlex sees a single logical line.
        logical = shell.replace("\\\n", " ")
        # shlex.split raises ValueError on unmatched quotes.
        shlex.split(logical)

    @pytest.mark.parametrize("file_name", _WEIRD_FILE_NAMES)
    def test_readscriptoutput_command_parseable(self, file_name):
        cmd = ReadScriptOutput(
            file_name=file_name,
            target_table="t",
        )
        _make_pipeline_with_command(cmd)
        shell = cmd.shell_command()
        logical = shell.replace("\\\n", " ")
        shlex.split(logical)

    @pytest.mark.parametrize("file_name", _WEIRD_FILE_NAMES)
    def test_writefile_command_parseable(self, file_name):
        cmd = WriteFile(
            dest_file_name=file_name,
            sql_statement="SELECT 1",
        )
        _make_pipeline_with_command(cmd)
        shell = cmd.shell_command()
        logical = shell.replace("\\\n", " ")
        shlex.split(logical)
