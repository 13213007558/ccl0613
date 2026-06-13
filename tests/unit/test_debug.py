from __future__ import annotations

import importlib.metadata
from unittest import mock

from flake8.main import debug
from flake8.plugins import finder


def test_debug_information():
    def _plugin(pkg, version, ep_name, parameters):
        return finder.LoadedPlugin(
            finder.Plugin(
                pkg,
                version,
                importlib.metadata.EntryPoint(
                    ep_name, "dne:dne", "flake8.extension",
                ),
            ),
            None,
            parameters,
        )

    plugins = finder.Plugins(
        checkers=finder.Checkers(
            tree=[
                _plugin("pkg1", "1.2.3", "X1", {"tree": True}),
                _plugin(
                    "pkg1",
                    "1.2.3",
                    "X2",
                    {"logical_line": True, "max_line_length": False},
                ),
                _plugin(
                    "pkg2",
                    "4.5.6",
                    "X3",
                    {"physical_line": True, "indent_char": False},
                ),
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
        "plugin_parameters": [
            {"plugin": "pkg1[X1]", "parameters": {"tree": True}},
            {
                "plugin": "pkg1[X2]",
                "parameters": {"logical_line": True, "max_line_length": False},
            },
            {
                "plugin": "pkg2[X3]",
                "parameters": {"physical_line": True, "indent_char": False},
            },
        ],
        "platform": {
            "python_implementation": mock.ANY,
            "python_version": mock.ANY,
            "system": mock.ANY,
        },
    }
