# coding=UTF-8
"""Tests for the sqlean loading/fallback logic in ``litecli.sqlexecute``.

These tests inject a fake ``sqlean`` module via ``sys.modules`` so they exercise
the fallback behavior without requiring a real ``sqlean`` installation.
"""

import logging
import sqlite3
import sys
import types
from unittest import mock

from litecli.sqlexecute import _load_sqlite3


def _make_fake_sqlean(enable_all):
    module = types.ModuleType("sqlean")
    module.extensions = types.SimpleNamespace(enable_all=enable_all)
    return module


def test_uses_sqlean_and_enables_extensions_when_available():
    enable_all = mock.MagicMock()
    fake_sqlean = _make_fake_sqlean(enable_all)

    with mock.patch.dict(sys.modules, {"sqlean": fake_sqlean}):
        module = _load_sqlite3()

    assert module is fake_sqlean
    enable_all.assert_called_once_with()


def test_falls_back_to_sqlite3_when_enable_all_fails(caplog):
    # Simulate sqlean importing fine but failing to load its native extensions
    # (e.g. a binary/shared-library issue on the current platform).
    enable_all = mock.MagicMock(side_effect=OSError("dlopen failed"))
    fake_sqlean = _make_fake_sqlean(enable_all)

    with mock.patch.dict(sys.modules, {"sqlean": fake_sqlean}):
        with caplog.at_level(logging.WARNING, logger="litecli.sqlexecute"):
            module = _load_sqlite3()

    assert module is sqlite3
    enable_all.assert_called_once_with()
    assert any(record.levelno == logging.WARNING for record in caplog.records)


def test_falls_back_to_sqlite3_when_sqlean_missing():
    # Setting the entry to None makes ``import sqlean`` raise ImportError,
    # regardless of whether sqlean is actually installed.
    with mock.patch.dict(sys.modules, {"sqlean": None}):
        module = _load_sqlite3()

    assert module is sqlite3
