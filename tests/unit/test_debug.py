from __future__ import annotations

import importlib.metadata
from unittest import mock

from flake8.main import debug
from flake8.plugins import finder


def test_debug_information():
    def _plugin(pkg, version, ep_name):
        return finder.LoadedPlugin(
            finder.Plugin(
                pkg,
                version,
                importlib.metadata.EntryPoint(
                    ep_name, "dne:dne", "flake8.extension",
                ),
            ),
            None,
            {},
        )

    plugins = finder.Plugins(
        checkers=finder.Checkers(
            tree=[
                _plugin("pkg1", "1.2.3", "X1"),
                _plugin("pkg1", "1.2.3", "X2"),
                _plugin("pkg2", "4.5.6", "X3"),
            ],
            logical_line=[],
            physical_line=[],
        ),
        reporters={},
        disabled=[],
    )

    info = debug.information("9001", plugins)
    assert info == {
        "version": "9001",
        "plugins": [
            {"plugin": "pkg1", "version": "1.2.3"},
            {"plugin": "pkg2", "version": "4.5.6"},
        ],
        "platform": {
            "python_implementation": mock.ANY,
            "python_version": mock.ANY,
            "system": mock.ANY,
        },
    }


def test_explain_per_file_ignores_not_configured():
    out = debug.explain_per_file_ignores("foo.py", "")
    assert "No `per-file-ignores` rules are configured." in out


def test_explain_per_file_ignores_no_match():
    out = debug.explain_per_file_ignores("foo.py", "tests/*:E501")
    assert "No configured `per-file-ignores` rules match this file." in out
    assert "Final extended ignore codes: (none)" in out


def test_explain_per_file_ignores_single_match():
    out = debug.explain_per_file_ignores("foo.py", "*.py:E501,F401")
    assert "* *.py:" in out
    assert "Final extended ignore codes: E501, F401" in out


def test_explain_per_file_ignores_longest_pattern_wins():
    # both patterns match foo.py, but only the longest one's codes apply
    out = debug.explain_per_file_ignores(
        "foo.py", "*.py:F401 foo.py:E501,W503",
    )
    lines = out.splitlines()

    winner = next(line for line in lines if "foo.py:" in line)
    assert winner.startswith("  * ")

    shadowed = next(line for line in lines if "*.py:" in line)
    assert shadowed.startswith("    ")

    assert "Final extended ignore codes: E501, W503" in out
