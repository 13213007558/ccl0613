import pytest

from mara_pipelines.incremental_processing import file_dependencies


def test_hash_existing_files(tmp_path):
    """hash() reads existing files and produces a content-dependent hash"""
    (tmp_path / 'a.sql').write_text('SELECT 1')
    (tmp_path / 'b.sql').write_text('SELECT 2')

    first = file_dependencies.hash(tmp_path, ['a.sql', 'b.sql'])

    # deterministic for identical content
    assert first == file_dependencies.hash(tmp_path, ['a.sql', 'b.sql'])

    # changes when a dependency's content changes
    (tmp_path / 'a.sql').write_text('SELECT 42')
    assert first != file_dependencies.hash(tmp_path, ['a.sql', 'b.sql'])


def test_hash_missing_dependency_raises_clear_error(tmp_path):
    """A misconfigured dependency file name still fails, but with a clear message"""
    with pytest.raises(FileNotFoundError) as exc_info:
        file_dependencies.hash(tmp_path, ['does_not_exist.sql'])

    message = str(exc_info.value)
    # the message must name the offending dependency and the base path
    assert 'does_not_exist.sql' in message
    assert str(tmp_path) in message
    assert 'file_dependencies' in message

    # the original read error is preserved as the cause
    assert isinstance(exc_info.value.__cause__, FileNotFoundError)


def test_hash_reports_missing_dependency_among_existing(tmp_path):
    """When only one of several dependencies is missing, that one is named"""
    (tmp_path / 'present.sql').write_text('SELECT 1')

    with pytest.raises(FileNotFoundError) as exc_info:
        file_dependencies.hash(tmp_path, ['present.sql', 'typo.sql'])

    assert 'typo.sql' in str(exc_info.value)
