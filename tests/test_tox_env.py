"""Unit tests for tools.tox_env.

These verify that the ``TOX_*`` environment overrides are tokenized with shlex
so that ``--dburi`` URLs (and any value containing spaces) survive intact, and
that the per-backend defaults and ``--write-idents`` behaviour are correct.

"""

from __future__ import annotations

import pytest
from tools.tox_env import split_env_opts
from tools.tox_env import tox_database_opts

from alembic.testing import TestBase


class TestSplitEnvOpts(TestBase):
    def test_single_option(self):
        assert split_env_opts("--db=postgresql") == ["--db=postgresql"]

    def test_multiple_options(self):
        assert split_env_opts("-n4 --db=mysql") == ["-n4", "--db=mysql"]

    def test_empty_string(self):
        assert split_env_opts("") == []

    def test_dburi_without_spaces(self):
        assert split_env_opts(
            "--dburi postgresql://scott:tiger@localhost/test"
        ) == ["--dburi", "postgresql://scott:tiger@localhost/test"]

    def test_double_quoted_value_with_space_preserved(self):
        # the regression: a quoted URL containing a space must stay one token
        assert split_env_opts(
            '--dburi "postgresql://scott:tiger@localhost/my test db"'
        ) == ["--dburi", "postgresql://scott:tiger@localhost/my test db"]

    def test_single_quoted_value_with_space_preserved(self):
        assert split_env_opts(
            "--dburi 'mysql://scott:tiger@localhost/my test db'"
        ) == ["--dburi", "mysql://scott:tiger@localhost/my test db"]

    def test_shlex_fixes_what_str_split_breaks(self):
        # document the difference from the old ``str.split()`` behaviour: it
        # would split on the inner space and keep the quote characters, while
        # shlex yields a single clean token.
        value = '--dburi "postgresql://host/a b"'
        assert value.split() == ["--dburi", '"postgresql://host/a', 'b"']
        assert split_env_opts(value) == [
            "--dburi",
            "postgresql://host/a b",
        ]


class TestToxDatabaseOpts(TestBase):
    @pytest.mark.parametrize(
        "database, expected",
        [
            ("sqlite", ["--db=sqlite"]),
            ("postgresql", ["--db=postgresql"]),
            ("mysql", ["--db=mysql"]),
        ],
    )
    def test_default_when_env_unset(self, database, expected):
        assert tox_database_opts(database, environ={}) == expected

    @pytest.mark.parametrize("database", ["oracle", "mssql"])
    def test_default_appends_write_idents(self, database):
        assert tox_database_opts(database, environ={}) == [
            f"--db={database}",
            "--write-idents=db_idents.txt",
        ]

    def test_override_simple(self):
        env = {"TOX_POSTGRESQL": "--db=postgresql_psycopg"}
        assert tox_database_opts("postgresql", environ=env) == [
            "--db=postgresql_psycopg",
        ]

    def test_override_dburi_with_space(self):
        # the user's scenario: a --dburi value whose URL contains a space
        env = {
            "TOX_POSTGRESQL": (
                '--dburi "postgresql://scott:tiger@localhost/my test db"'
            )
        }
        assert tox_database_opts("postgresql", environ=env) == [
            "--dburi",
            "postgresql://scott:tiger@localhost/my test db",
        ]

    def test_override_multiple_tokens(self):
        env = {"TOX_MYSQL": "--db mysql --dbdriver pymysql"}
        assert tox_database_opts("mysql", environ=env) == [
            "--db",
            "mysql",
            "--dbdriver",
            "pymysql",
        ]

    def test_override_still_appends_write_idents(self):
        env = {"TOX_ORACLE": "--dburi 'oracle+oracledb://x/y z'"}
        assert tox_database_opts("oracle", environ=env) == [
            "--dburi",
            "oracle+oracledb://x/y z",
            "--write-idents=db_idents.txt",
        ]

    def test_unknown_database_raises_keyerror(self):
        with pytest.raises(KeyError):
            tox_database_opts("nosuchdb", environ={})

    def test_defaults_to_os_environ(self, monkeypatch):
        monkeypatch.setenv("TOX_MYSQL", "--db=mysql_pymysql")
        assert tox_database_opts("mysql") == ["--db=mysql_pymysql"]
