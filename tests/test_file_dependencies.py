"""Tests for file_dependencies hash() error handling"""
import pathlib
from unittest import mock

import pytest

from mara_pipelines.incremental_processing import file_dependencies


@pytest.fixture(autouse=True)
def _mock_config():
    """Mock config date functions so hash() doesn't need DB config."""
    with mock.patch(
        'mara_pipelines.incremental_processing.file_dependencies.config.first_date',
        return_value='2020-01-01',
    ), mock.patch(
        'mara_pipelines.incremental_processing.file_dependencies.config.last_date',
        return_value='2020-12-31',
    ):
        yield


def test_hash_with_existing_file(tmp_path: pathlib.Path):
    dep_file = tmp_path / 'query.sql'
    dep_file.write_text('SELECT 1')

    result = file_dependencies.hash(tmp_path, ['query.sql'])

    assert isinstance(result, str)
    assert len(result) > 0


def test_hash_with_multiple_existing_files(tmp_path: pathlib.Path):
    (tmp_path / 'a.sql').write_text('SELECT 1')
    (tmp_path / 'b.sql').write_text('SELECT 2')

    result = file_dependencies.hash(tmp_path, ['a.sql', 'b.sql'])

    assert isinstance(result, str)
    # Two files should produce a longer hash string than one
    single = file_dependencies.hash(tmp_path, ['a.sql'])
    assert len(result) > len(single)


def test_hash_missing_file_raises_with_clear_message(tmp_path: pathlib.Path):
    with pytest.raises(FileNotFoundError) as exc_info:
        file_dependencies.hash(tmp_path, ['nonexistent.sql'])

    msg = str(exc_info.value)
    assert 'nonexistent.sql' in msg
    assert str(tmp_path) in msg
    assert 'base path' in msg


def test_hash_multiple_deps_one_missing_identifies_bad_file(tmp_path: pathlib.Path):
    (tmp_path / 'good.sql').write_text('SELECT 1')

    with pytest.raises(FileNotFoundError) as exc_info:
        file_dependencies.hash(tmp_path, ['good.sql', 'bad.sql'])

    msg = str(exc_info.value)
    assert 'bad.sql' in msg
    assert str(tmp_path) in msg


def test_hash_directory_instead_of_file(tmp_path: pathlib.Path):
    (tmp_path / 'a_directory').mkdir()

    with pytest.raises((FileNotFoundError, IsADirectoryError, OSError)):
        file_dependencies.hash(tmp_path, ['a_directory'])


def test_hash_empty_dependencies_list(tmp_path: pathlib.Path):
    result = file_dependencies.hash(tmp_path, [])
    # Should still return the date-based portion without error
    assert '2020-01-01' in result
    assert '2020-12-31' in result
