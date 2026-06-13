"""Tests for sqlean fallback logic.

These tests verify that LiteCli starts correctly even when the ``sqlean``
package is installed but fails at runtime (e.g. missing native library or
binary incompatibility).  They do NOT require a real ``sqlean`` installation
-- failures are simulated with ``unittest.mock.patch``.
"""

from __future__ import annotations

import importlib
import sys
import types
from unittest.mock import patch

import pytest


def _fresh_import(module_name: str):
    """Remove *module_name* from ``sys.modules`` and re-import it.

    This ensures module-level ``try / except`` blocks are re-evaluated so we
    can test different failure scenarios within a single test run.
    """
    sys.modules.pop(module_name, None)
    return importlib.import_module(module_name)


# ---------------------------------------------------------------------------
# sqlexecute module -- the primary import site with enable_all()
# ---------------------------------------------------------------------------


class TestSqlexecuteFallback:
    """Fallback behaviour in ``litecli.sqlexecute``."""

    def setup_method(self):
        # Ensure a clean slate before each test.
        for mod in list(sys.modules):
            if mod.startswith("litecli"):
                sys.modules.pop(mod, None)

    def teardown_method(self):
        # Restore real modules so other test files are unaffected.
        for mod in list(sys.modules):
            if mod.startswith("litecli"):
                sys.modules.pop(mod, None)

    # -- happy path: sqlean works ------------------------------------------

    def test_sqlean_available_and_enable_all_succeeds(self):
        """When sqlean imports and enable_all() succeeds, sqlean is used."""
        fake_sqlean = types.ModuleType("sqlean")
        fake_sqlean.extensions = types.SimpleNamespace(enable_all=lambda: None)
        fake_sqlean.OperationalError = Exception
        fake_sqlean.connect = lambda **kw: None

        with patch.dict(sys.modules, {"sqlean": fake_sqlean}):
            mod = _fresh_import("litecli.sqlexecute")

        # The module-level ``sqlite3`` alias should be the fake sqlean.
        assert mod.sqlite3 is fake_sqlean

    # -- failure path: import succeeds but enable_all() raises -------------

    def test_sqlean_enable_all_fails_falls_back_to_sqlite3(self):
        """If enable_all() raises, fall back to stdlib sqlite3."""
        fake_sqlean = types.ModuleType("sqlean")
        fake_sqlean.extensions = types.SimpleNamespace(
            enable_all=lambda: (_ for _ in ()).throw(OSError("missing dylib"))
        )

        with patch.dict(sys.modules, {"sqlean": fake_sqlean}):
            mod = _fresh_import("litecli.sqlexecute")

        import sqlite3 as real_sqlite3

        assert mod.sqlite3 is real_sqlite3

    def test_sqlean_enable_all_attribute_error_falls_back(self):
        """If sqlean has no ``extensions`` attribute, fall back gracefully."""
        fake_sqlean = types.ModuleType("sqlean")
        # No ``extensions`` attribute at all.

        with patch.dict(sys.modules, {"sqlean": fake_sqlean}):
            mod = _fresh_import("litecli.sqlexecute")

        import sqlite3 as real_sqlite3

        assert mod.sqlite3 is real_sqlite3

    def test_sqlean_enable_all_generic_exception_falls_back(self):
        """Any other exception from enable_all() still triggers fallback."""
        fake_sqlean = types.ModuleType("sqlean")
        fake_sqlean.extensions = types.SimpleNamespace(
            enable_all=lambda: (_ for _ in ()).throw(RuntimeError("unknown"))
        )

        with patch.dict(sys.modules, {"sqlean": fake_sqlean}):
            mod = _fresh_import("litecli.sqlexecute")

        import sqlite3 as real_sqlite3

        assert mod.sqlite3 is real_sqlite3

    # -- sqlean not installed at all ---------------------------------------

    def test_sqlean_not_installed_falls_back(self):
        """When sqlean is not importable, stdlib sqlite3 is used."""
        # Ensure sqlean is absent from sys.modules and make import fail.
        with patch.dict(sys.modules, {"sqlean": None}):
            mod = _fresh_import("litecli.sqlexecute")

        import sqlite3 as real_sqlite3

        assert mod.sqlite3 is real_sqlite3


# ---------------------------------------------------------------------------
# main module -- _load_sqlite3() helper
# ---------------------------------------------------------------------------


class TestMainLoadSqlite3:
    """Fallback behaviour in ``litecli.main._load_sqlite3``."""

    def setup_method(self):
        for mod in list(sys.modules):
            if mod.startswith("litecli"):
                sys.modules.pop(mod, None)

    def teardown_method(self):
        for mod in list(sys.modules):
            if mod.startswith("litecli"):
                sys.modules.pop(mod, None)

    def _import_load_sqlite3(self):
        """Import ``litecli.main`` and return its ``_load_sqlite3`` function."""
        mod = _fresh_import("litecli.main")
        return mod._load_sqlite3

    def test_sqlean_available(self):
        fake_sqlean = types.ModuleType("sqlean")
        fake_sqlean.OperationalError = Exception
        fake_sqlean.sqlite_version = "3.99.0"

        with patch.dict(sys.modules, {"sqlean": fake_sqlean}):
            loader = self._import_load_sqlite3()
            result = loader()

        assert result is fake_sqlean

    def test_sqlean_import_error_falls_back(self):
        with patch.dict(sys.modules, {"sqlean": None}):
            loader = self._import_load_sqlite3()
            result = loader()

        import sqlite3 as real_sqlite3

        assert result is real_sqlite3

    def test_sqlean_runtime_error_falls_back(self):
        """If importing sqlean itself raises a non-ImportError, fall back."""

        class _BrokenModule(types.ModuleType):
            def __getattr__(self, name):
                raise OSError("native library not found")

        fake_sqlean = _BrokenModule("sqlean")

        with patch.dict(sys.modules, {"sqlean": fake_sqlean}):
            loader = self._import_load_sqlite3()
            result = loader()

        import sqlite3 as real_sqlite3

        assert result is real_sqlite3
