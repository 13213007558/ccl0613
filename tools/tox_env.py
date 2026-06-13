"""Build pytest command-line options from ``TOX_*`` environment overrides.

These helpers translate the ``TOX_WORKERS`` and per-backend ``TOX_<DB>``
environment variables used by the nox sessions into argument lists for pytest.
They live in their own module, separate from ``tools.toxnox``, so that they can
be imported and unit-tested without requiring ``nox`` to be installed -- for
example from inside the test session virtualenv, which does not depend on nox.

"""

from __future__ import annotations

import os
import shlex
from typing import Mapping
from typing import Optional


# Maps each database backend to the (environment variable, default value) pair
# used to build its pytest options.  The defaults intentionally use the
# ``--db=<name>`` equals form to avoid
# https://github.com/pytest-dev/pytest/issues/13913
_DATABASE_DEFAULTS: dict[str, tuple[str, str]] = {
    "sqlite": ("TOX_SQLITE", "--db=sqlite"),
    "postgresql": ("TOX_POSTGRESQL", "--db=postgresql"),
    "mysql": ("TOX_MYSQL", "--db=mysql"),
    "oracle": ("TOX_ORACLE", "--db=oracle"),
    "mssql": ("TOX_MSSQL", "--db=mssql"),
}

# Backends that need pytest to write out database identifiers so that
# reap_dbs.py can clean them up afterwards.
_WRITE_IDENTS_BACKENDS = frozenset({"oracle", "mssql"})

_WRITE_IDENTS_OPT = "--write-idents=db_idents.txt"


def split_env_opts(value: str) -> list[str]:
    """Split a ``TOX_*`` option string into individual argv tokens.

    This uses ``shlex.split`` rather than ``str.split`` so that a quoted value
    containing whitespace is kept as a single argument instead of being broken
    apart on spaces.  The motivating case is a ``--dburi`` whose URL contains a
    space, which ``str.split`` would otherwise shred into several broken tokens
    (and would also leave the surrounding quote characters in place).

    """
    return shlex.split(value)


def tox_database_opts(
    database: str,
    environ: Optional[Mapping[str, str]] = None,
) -> list[str]:
    """Return the pytest options that select and configure ``database``.

    When the backend's ``TOX_<DATABASE>`` environment variable is set its value
    overrides the default ``--db=<database>`` option and is tokenized with
    ``split_env_opts``.  For backends that require it the ``--write-idents``
    option is appended so the identifiers can be reaped later.

    ``environ`` defaults to ``os.environ`` and exists so the resolution can be
    exercised directly in tests.  An unknown ``database`` raises ``KeyError``.

    """
    if environ is None:
        environ = os.environ

    env_var, default = _DATABASE_DEFAULTS[database]
    opts = split_env_opts(environ.get(env_var, default))

    if database in _WRITE_IDENTS_BACKENDS:
        opts.append(_WRITE_IDENTS_OPT)

    return opts
