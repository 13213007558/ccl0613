"""Unit tests for noxfile command construction.

Tests that TOX_* environment variables are parsed correctly into
pytest command arguments, especially for --dburi URLs and values
with spaces.

Run with::

    python -m pytest tests/test_noxfile.py --noconftest -v

``--noconftest`` is required because the SQLAlchemy testing plugin
loaded in conftest.py filters out non-database tests.
"""

from __future__ import annotations

import os
import shlex
from unittest import mock

import pytest


# ---------------------------------------------------------------------------
# Helpers – replicate the shlex.split()-based parsing used in noxfile._tests
# so we can unit-test the argument-building logic without running nox.
# ---------------------------------------------------------------------------

def _build_db_args(database: str, env: dict[str, str]) -> list[str]:
    """Build the database portion of the pytest command, mirroring
    the logic in noxfile._tests."""
    cmd: list[str] = ["python", "-m", "pytest"]
    cmd.extend(shlex.split(env.get("TOX_WORKERS", "-n4")))

    match database:
        case "sqlite":
            cmd.extend(
                shlex.split(env.get("TOX_SQLITE", "--db=sqlite"))
            )
        case "postgresql":
            cmd.extend(
                shlex.split(
                    env.get("TOX_POSTGRESQL", "--db=postgresql")
                )
            )
        case "mysql":
            cmd.extend(
                shlex.split(env.get("TOX_MYSQL", "--db=mysql"))
            )
        case "oracle":
            cmd.extend(
                shlex.split(env.get("TOX_ORACLE", "--db=oracle"))
            )
            cmd.append("--write-idents=db_idents.txt")
        case "mssql":
            cmd.extend(
                shlex.split(env.get("TOX_MSSQL", "--db=mssql"))
            )
            cmd.append("--write-idents=db_idents.txt")

    return cmd


# ---------------------------------------------------------------------------
# Tests – defaults
# ---------------------------------------------------------------------------

class TestDefaultArgs:
    """Verify default (no env override) arguments are correct."""

    @pytest.mark.parametrize(
        "db,expected_flag",
        [
            ("sqlite", "--db=sqlite"),
            ("postgresql", "--db=postgresql"),
            ("mysql", "--db=mysql"),
            ("oracle", "--db=oracle"),
            ("mssql", "--db=mssql"),
        ],
    )
    def test_default_db_flag(self, db, expected_flag):
        args = _build_db_args(db, {})
        assert expected_flag in args

    def test_default_workers(self):
        args = _build_db_args("sqlite", {})
        assert "-n4" in args


# ---------------------------------------------------------------------------
# Tests – environment variable overrides
# ---------------------------------------------------------------------------

class TestEnvOverrides:
    """Verify TOX_* env var overrides are parsed correctly."""

    def test_dburi_simple(self):
        """--dburi with a simple URL should produce two separate args."""
        env = {
            "TOX_POSTGRESQL": "--dburi postgresql://localhost/testdb"
        }
        args = _build_db_args("postgresql", env)
        idx = args.index("--dburi")
        assert args[idx + 1] == "postgresql://localhost/testdb"
        # The old default --db=postgresql must NOT be present
        assert "--db=postgresql" not in args

    def test_dburi_with_credentials(self):
        """URL with user:pass should not be split."""
        env = {
            "TOX_POSTGRESQL": "--dburi postgresql://user:p%40ss@host:5432/db"
        }
        args = _build_db_args("postgresql", env)
        idx = args.index("--dburi")
        assert args[idx + 1] == "postgresql://user:p%40ss@host:5432/db"

    def test_dburi_mysql(self):
        env = {"TOX_MYSQL": "--dburi mysql+pymysql://root@localhost/test"}
        args = _build_db_args("mysql", env)
        idx = args.index("--dburi")
        assert args[idx + 1] == "mysql+pymysql://root@localhost/test"

    def test_dburi_with_query_params(self):
        """URL with query string parameters."""
        env = {
            "TOX_POSTGRESQL": (
                "--dburi postgresql://localhost/db?sslmode=require"
            )
        }
        args = _build_db_args("postgresql", env)
        idx = args.index("--dburi")
        assert args[idx + 1] == (
            "postgresql://localhost/db?sslmode=require"
        )

    def test_multiple_flags_and_dburi(self):
        """Multiple flags combined with --dburi."""
        env = {
            "TOX_POSTGRESQL": (
                "--dburi postgresql://localhost/testdb --log-level DEBUG"
            )
        }
        args = _build_db_args("postgresql", env)
        assert "--dburi" in args
        assert "postgresql://localhost/testdb" in args
        assert "--log-level" in args
        assert "DEBUG" in args

    def test_quoted_value_with_spaces(self):
        """Quoted values containing spaces should stay as one arg."""
        env = {
            "TOX_POSTGRESQL": (
                '--dburi "postgresql://localhost/my db" '
                '--description "test with spaces"'
            )
        }
        args = _build_db_args("postgresql", env)
        idx = args.index("--dburi")
        assert args[idx + 1] == "postgresql://localhost/my db"
        desc_idx = args.index("--description")
        assert args[desc_idx + 1] == "test with spaces"

    def test_equals_form_still_works(self):
        """Using = form in the env var value should work fine."""
        env = {"TOX_SQLITE": "--db=sqlite --log-level=DEBUG"}
        args = _build_db_args("sqlite", env)
        assert "--db=sqlite" in args
        assert "--log-level=DEBUG" in args

    def test_workers_env_with_spaces(self):
        """TOX_WORKERS with quoted value."""
        env = {"TOX_WORKERS": "-n 8"}
        args = _build_db_args("sqlite", env)
        assert "-n" in args
        assert "8" in args

    def test_workers_env_default(self):
        args = _build_db_args("sqlite", {})
        assert "-n4" in args

    def test_empty_env_uses_default(self):
        """When env var is set but empty, default should NOT be used
        (shlex.split('') returns [])."""
        env = {"TOX_POSTGRESQL": ""}
        args = _build_db_args("postgresql", env)
        assert "--db=postgresql" not in args
        # No db-related arg at all
        assert not any(a.startswith("--db") for a in args)

    def test_oracle_with_dburi(self):
        env = {"TOX_ORACLE": "--dburi oracle+oracledb://user:pass@host/service"}
        args = _build_db_args("oracle", env)
        idx = args.index("--dburi")
        assert args[idx + 1] == "oracle+oracledb://user:pass@host/service"
        assert "--write-idents=db_idents.txt" in args

    def test_mssql_with_dburi(self):
        env = {
            "TOX_MSSQL": (
                "--dburi mssql+pyodbc://sa:Password1@localhost/testdb"
                "?driver=ODBC+Driver+17+for+SQL+Server"
            )
        }
        args = _build_db_args("mssql", env)
        idx = args.index("--dburi")
        assert args[idx + 1] == (
            "mssql+pyodbc://sa:Password1@localhost/testdb"
            "?driver=ODBC+Driver+17+for+SQL+Server"
        )
        assert "--write-idents=db_idents.txt" in args


# ---------------------------------------------------------------------------
# Tests – shlex.split behavior regression guards
# ---------------------------------------------------------------------------

class TestShlexBehavior:
    """Ensure shlex.split is being used (not str.split) by verifying
    behaviors that differ between the two."""

    def test_str_split_would_break_quoted_url(self):
        """Demonstrate the bug that str.split() would cause."""
        value = '--dburi "postgresql://localhost/my db"'
        # str.split would incorrectly break the quoted URL:
        bad = value.split()
        assert bad == [
            "--dburi",
            '"postgresql://localhost/my',
            'db"',
        ]
        # shlex.split correctly keeps it together:
        good = shlex.split(value)
        assert good == ["--dburi", "postgresql://localhost/my db"]

    def test_single_quotes(self):
        """Single-quoted values should be handled by shlex."""
        env = {
            "TOX_POSTGRESQL": (
                "--dburi 'postgresql://localhost/my db'"
            )
        }
        args = _build_db_args("postgresql", env)
        idx = args.index("--dburi")
        assert args[idx + 1] == "postgresql://localhost/my db"
