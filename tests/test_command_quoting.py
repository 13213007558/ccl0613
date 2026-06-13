"""
Tests that the file import/export commands in ``mara_pipelines.commands.files``
build shell commands with safely quoted paths, even when ``data_dir()`` or the
file names contain spaces, quotes, ``$``, backticks or backslashes.

These tests only exercise *command generation* - no database connection or
external process is required. A PostgreSQL/BigQuery alias is registered purely
so the command builders have something to dispatch on; the databases are never
contacted.
"""

import pathlib
import shlex

import pytest

import mara_db.config
import mara_db.dbs
import mara_db.shell
from mara_db import dbs, formats

import mara_pipelines.config
from mara_pipelines.commands.files import ReadFile, ReadScriptOutput, WriteFile, Compression
from mara_pipelines.pipelines import Pipeline, Task


# A directory whose name contains every character class that naive
# double-quoting (``"..."``) fails to protect: a space, double quotes, a dollar
# sign, a backtick (command substitution) and a backslash.
DATA_DIR = pathlib.Path('/tmp') / 'da ta "dir" $x `y` \\z'

# A file name that additionally embeds a command-substitution payload. If a
# command were built unsafely, expanding it in a shell would run ``touch hacked``.
EVIL_FILE = 'na me "$(touch hacked)".csv'


@pytest.fixture(autouse=True)
def offline_config(monkeypatch):
    """Register an offline default db alias and a hostile ``data_dir``.

    ``monkeypatch`` restores everything after each test, so nothing leaks into
    other test modules.
    """
    monkeypatch.setattr(
        mara_db.config, 'databases',
        lambda: {'dwh': dbs.PostgreSQLDB(host='localhost', database='test')})
    monkeypatch.setattr(mara_pipelines.config, 'default_db_alias', lambda: 'dwh')
    monkeypatch.setattr(mara_pipelines.config, 'data_dir', lambda: str(DATA_DIR))


def _shell_command(command) -> str:
    """Attach a command to a Pipeline/Task (so ``base_path()``-relative paths
    resolve) and return its generated shell command, without running it."""
    pipeline = Pipeline(id='quoting', description='offline quoting test', base_path=DATA_DIR)
    pipeline.add(Task(id='task', description='holds the command', commands=[command]))
    return command.shell_command()


def _assert_path_safely_quoted(command: str, expected_path: pathlib.Path):
    """Assert that ``expected_path`` appears in ``command`` as a single, safely
    quoted shell token (and that the old naive double-quoted form is gone)."""
    expected = str(expected_path)

    # The path must be emitted via shell-safe quoting ...
    assert shlex.quote(expected) in command, \
        f'{shlex.quote(expected)!r} not found in generated command:\n{command}'

    # ... and the previous, broken ``"<path>"`` interpolation must not reappear.
    assert f'"{expected}"' not in command, \
        f'path is still naively double-quoted in:\n{command}'

    # The command must tokenize and yield the path as exactly one argument,
    # which proves any embedded metacharacters are inert (treated as data).
    tokens = shlex.split(command)
    assert expected in tokens, \
        f'{expected!r} did not survive as a single token; got {tokens!r}'


def test_read_file_quotes_data_file():
    command = _shell_command(
        ReadFile(file_name=EVIL_FILE, compression=Compression.NONE,
                 target_table='some_table', file_format=formats.CsvFormat()))
    _assert_path_safely_quoted(command, DATA_DIR / EVIL_FILE)


def test_read_file_quotes_mapper_script():
    mapper = 'map per.py'
    command = _shell_command(
        ReadFile(file_name=EVIL_FILE, compression=Compression.NONE,
                 target_table='some_table', mapper_script_file_name=mapper,
                 file_format=formats.CsvFormat()))
    # both the data file and the mapper script path must be quoted
    _assert_path_safely_quoted(command, DATA_DIR / EVIL_FILE)
    _assert_path_safely_quoted(command, DATA_DIR / mapper)


def test_read_file_quotes_data_file_when_compressed():
    command = _shell_command(
        ReadFile(file_name=EVIL_FILE, compression=Compression.GZIP,
                 target_table='some_table', file_format=formats.CsvFormat()))
    assert command.startswith('gunzip -d -c ')
    _assert_path_safely_quoted(command, DATA_DIR / EVIL_FILE)


def test_read_file_quotes_data_file_for_bigquery(monkeypatch):
    # BigQuery's copy_from_stdin_command needs real credentials, so replace it
    # with a sentinel - we only care about how the data file path is appended.
    monkeypatch.setattr(mara_db.shell, 'copy_from_stdin_command',
                        lambda *args, **kwargs: 'BQLOAD')
    monkeypatch.setattr(
        mara_db.config, 'databases',
        lambda: {'bq': dbs.BigQueryDB(service_account_json_file_name='x',
                                      gcloud_gcs_bucket_name='bucket')})

    command = _shell_command(
        ReadFile(file_name=EVIL_FILE, compression=Compression.NONE,
                 target_table='some_table', db_alias='bq',
                 file_format=formats.CsvFormat()))

    assert command.startswith('BQLOAD ')
    _assert_path_safely_quoted(command, DATA_DIR / EVIL_FILE)


def test_read_script_output_quotes_script_path():
    command = _shell_command(
        ReadScriptOutput(file_name=EVIL_FILE, target_table='some_table',
                         pipe_format=formats.CsvFormat()))
    _assert_path_safely_quoted(command, DATA_DIR / EVIL_FILE)


def test_write_file_quotes_destination_path():
    command = _shell_command(
        WriteFile(dest_file_name=EVIL_FILE, sql_statement='SELECT 1',
                  format=formats.CsvFormat()))
    _assert_path_safely_quoted(command, DATA_DIR / EVIL_FILE)
