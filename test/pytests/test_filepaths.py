import importlib.util
import os
from pathlib import Path
import platform
import sys
from types import ModuleType
from typing import Any

import pytest

from mycli.packages import filepaths


def load_filepaths_variant(
    monkeypatch: pytest.MonkeyPatch,
    *,
    os_name: str,
    system_name: str,
) -> ModuleType:
    module_path = str(Path(filepaths.__file__).resolve())
    monkeypatch.setattr(os, 'name', os_name, raising=False)
    monkeypatch.setattr(platform, 'system', lambda: system_name)
    module_name = f'filepaths_variant_{os_name}_{system_name}'
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.skipif(os.name == 'nt', reason='todo: unknown')
def test_default_socket_dirs_import_variants(monkeypatch: pytest.MonkeyPatch) -> None:
    darwin = load_filepaths_variant(monkeypatch, os_name='posix', system_name='Darwin')
    assert darwin.DEFAULT_SOCKET_DIRS == ['/tmp']

    linux = load_filepaths_variant(monkeypatch, os_name='posix', system_name='Linux')
    assert linux.DEFAULT_SOCKET_DIRS == ['/var/run', '/var/lib']

    windows = load_filepaths_variant(monkeypatch, os_name='nt', system_name='Windows')
    assert windows.DEFAULT_SOCKET_DIRS == []


def test_list_path_lists_sql_files_and_directories(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / '.hidden.sql').write_text('select 1\n', encoding='utf-8')
    (tmp_path / 'visible.SQL').write_text('select 1\n', encoding='utf-8')
    (tmp_path / 'notes.txt').write_text('ignored\n', encoding='utf-8')
    (tmp_path / 'folder').mkdir()

    assert filepaths.list_path(str(tmp_path)) == ['visible.SQL', 'folder/']
    assert filepaths.list_path(str(tmp_path / 'missing')) == []


def test_complete_path_and_parse_path() -> None:
    assert filepaths.complete_path('abc', '') == 'abc'
    assert filepaths.complete_path('abcdef', 'abc') == 'abcdef'
    assert filepaths.complete_path('docs', '~') == os.path.join('~', 'docs')
    assert filepaths.complete_path('docs', 'other') == ''

    assert filepaths.parse_path('') == ('', '', 0)
    assert filepaths.parse_path('/tmp/query.sql') == ('/tmp', 'query.sql', -9)
    assert filepaths.parse_path('/tmp/dir/') == ('/tmp/dir', '', 0)


@pytest.mark.skipif(os.name == 'nt', reason='todo: unknown')
def test_suggest_path_branches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'query.sql').write_text('select 1\n', encoding='utf-8')
    (tmp_path / 'subdir').mkdir()

    assert filepaths.suggest_path('') == [
        os.path.abspath(os.sep),
        '~',
        os.curdir,
        os.pardir,
        'query.sql',
        'subdir/',
    ]

    assert filepaths.suggest_path('relative') == ['query.sql', 'subdir/']

    home = tmp_path / 'home'
    home.mkdir()
    (home / 'from_home.sql').write_text('select 1\n', encoding='utf-8')
    monkeypatch.setattr(os.path, 'expanduser', lambda path: str(home))
    assert filepaths.suggest_path('~/f') == ['from_home.sql']

    nested = tmp_path / 'nested'
    nested.mkdir()
    (nested / 'inside.sql').write_text('select 1\n', encoding='utf-8')
    assert filepaths.suggest_path(str(nested / 'missing.sql')) == ['inside.sql']


def test_dir_path_exists(tmp_path: Path) -> None:
    existing = tmp_path / 'logs' / 'mycli.log'
    existing.parent.mkdir()
    assert filepaths.dir_path_exists(str(existing)) is True
    assert filepaths.dir_path_exists(str(tmp_path / 'missing' / 'mycli.log')) is False


@pytest.mark.skipif(os.name == 'nt', reason='todo: unknown')
def test_guess_socket_location_returns_matching_socket(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(filepaths, 'DEFAULT_SOCKET_DIRS', ['/a', '/b'])
    monkeypatch.setattr(filepaths.os.path, 'exists', lambda path: path == '/b')
    monkeypatch.setattr(
        filepaths.os,
        'walk',
        lambda directory, topdown=True: iter([
            ('/b', ['mysql-data', 'other'], ['mysqlx.sock', 'mysql.socket']),
        ]),
    )
    assert filepaths.guess_socket_location() == '/b/mysql.socket'


def test_guess_socket_location_prunes_dirs_and_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(filepaths, 'DEFAULT_SOCKET_DIRS', ['/a'])
    monkeypatch.setattr(filepaths.os.path, 'exists', lambda path: True)
    walked_dirs: list[list[str]] = []

    def fake_walk(directory: str, topdown: bool = True) -> Any:
        dirs = ['mysql-data', 'tmp', 'mysqlx', 'other']
        walked_dirs.append(dirs)
        yield (directory, dirs, ['mysqlx.sock', 'readme.txt'])

    monkeypatch.setattr(filepaths.os, 'walk', fake_walk)
    assert filepaths.guess_socket_location() is None
    assert walked_dirs[0] == ['mysql-data', 'mysqlx']


def test_list_path_resolves_entries_relative_to_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / 'migrations'
    target.mkdir()
    (target / '001_init.sql').write_text('select 1\n', encoding='utf-8')
    (target / '002_more.SQL').write_text('select 1\n', encoding='utf-8')
    (target / '.hidden.sql').write_text('select 1\n', encoding='utf-8')
    (target / 'notes.txt').write_text('ignored\n', encoding='utf-8')
    (target / 'archive').mkdir()

    # Operate from a different cwd so entries must be resolved relative to
    # root_dir. Regression: the subdirectory used to be dropped (and the file
    # below misclassified as a dir) because isdir() checked names against cwd.
    work = tmp_path / 'elsewhere'
    work.mkdir()
    (work / '001_init.sql').mkdir()  # cwd dir colliding with a target *file*
    monkeypatch.chdir(work)

    assert filepaths.list_path(str(target)) == ['001_init.sql', '002_more.SQL', 'archive/']


@pytest.mark.skipif(os.name == 'nt', reason='todo: unknown')
def test_suggest_path_lists_relative_directory_contents(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    migrations = tmp_path / 'migrations'
    migrations.mkdir()
    (migrations / '001_init.sql').write_text('select 1\n', encoding='utf-8')
    (migrations / '002_more.SQL').write_text('select 1\n', encoding='utf-8')
    (migrations / '.secret.sql').write_text('select 1\n', encoding='utf-8')
    (migrations / 'README.md').write_text('x\n', encoding='utf-8')
    (migrations / 'archive').mkdir()

    expected = ['001_init.sql', '002_more.SQL', 'archive/']
    # The reported case: an explicit relative prefix.
    assert filepaths.suggest_path('./migrations/') == expected
    # A relative path without the leading ./ should behave the same.
    assert filepaths.suggest_path('migrations/') == expected


@pytest.mark.skipif(os.name == 'nt', reason='todo: unknown')
def test_suggest_path_relative_partial_path_splits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    migrations = tmp_path / 'migrations'
    migrations.mkdir()
    (migrations / '001_init.sql').write_text('select 1\n', encoding='utf-8')
    (migrations / '002_more.sql').write_text('select 1\n', encoding='utf-8')

    # A partial (non-existent) path splits off the last component so the
    # parent directory is listed for the completer to match against.
    assert filepaths.suggest_path('./migrations/001') == ['001_init.sql', '002_more.sql']


@pytest.mark.skipif(os.name == 'nt', reason='todo: unknown')
def test_relative_source_path_completion_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    migrations = tmp_path / 'migrations'
    migrations.mkdir()
    (migrations / '001_init.sql').write_text('select 1\n', encoding='utf-8')
    (migrations / '002_more.sql').write_text('select 1\n', encoding='utf-8')
    (migrations / 'archive').mkdir()

    def complete(word: str) -> list[str]:
        # Mirrors SQLCompleter.find_files: parse, suggest, then filter.
        _base, last, _pos = filepaths.parse_path(word)
        results = []
        for name in filepaths.suggest_path(word):
            suggestion = filepaths.complete_path(name, last)
            if suggestion:
                results.append(suggestion)
        return results

    # `source ./migrations/` -> all sql files plus the subdirectory.
    assert complete('./migrations/') == ['001_init.sql', '002_more.sql', 'archive/']
    # `source ./migrations/001` -> narrowed to the matching sql file.
    assert complete('./migrations/001') == ['001_init.sql']
