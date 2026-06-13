from __future__ import annotations

import importlib.metadata
from unittest import mock

from flake8.main import debug
from flake8.plugins import finder


def _make_plugin(pkg, version, ep_name):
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


def test_debug_information():
    plugins = finder.Plugins(
        checkers=finder.Checkers(
            tree=[
                _make_plugin("pkg1", "1.2.3", "X1"),
                _make_plugin("pkg1", "1.2.3", "X2"),
                _make_plugin("pkg2", "4.5.6", "X3"),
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
        "disabled_plugins": [],
        "config": {
            "path": None,
            "extra": [],
        },
        "platform": {
            "python_implementation": mock.ANY,
            "python_version": mock.ANY,
            "system": mock.ANY,
        },
    }


def test_debug_information_with_disabled_plugins():
    """Disabled (off-by-default) plugins appear in disabled_plugins."""
    plugins = finder.Plugins(
        checkers=finder.Checkers(
            tree=[_make_plugin("pkg1", "1.0.0", "X1")],
            logical_line=[],
            physical_line=[],
        ),
        reporters={},
        disabled=[
            _make_plugin("pkg-off", "2.0.0", "Y1"),
            _make_plugin("pkg-off", "2.0.0", "Y2"),
            _make_plugin("pkg-other", "3.0.0", "Z1"),
        ],
    )

    info = debug.information("9001", plugins)
    assert info["plugins"] == [{"plugin": "pkg1", "version": "1.0.0"}]
    assert info["disabled_plugins"] == [
        {"plugin": "pkg-off", "version": "2.0.0"},
        {"plugin": "pkg-other", "version": "3.0.0"},
    ]


def test_debug_information_excludes_flake8_and_local_from_disabled():
    """Packages named 'flake8' or 'local' are excluded from disabled too."""
    plugins = finder.Plugins(
        checkers=finder.Checkers(
            tree=[], logical_line=[], physical_line=[],
        ),
        reporters={},
        disabled=[
            _make_plugin("flake8", "7.0.0", "F1"),
            _make_plugin("local", "local", "L1"),
            _make_plugin("real-pkg", "1.0.0", "R1"),
        ],
    )

    info = debug.information("9001", plugins)
    assert info["disabled_plugins"] == [
        {"plugin": "real-pkg", "version": "1.0.0"},
    ]


def test_debug_information_with_config_file():
    """Config file path is surfaced in the bug report."""
    plugins = finder.Plugins(
        checkers=finder.Checkers(
            tree=[], logical_line=[], physical_line=[],
        ),
        reporters={},
        disabled=[],
    )

    info = debug.information(
        "9001",
        plugins,
        config_file="/home/user/project/setup.cfg",
    )
    assert info["config"] == {
        "path": "/home/user/project/setup.cfg",
        "extra": [],
    }


def test_debug_information_with_extra_config_files():
    """Extra (--append-config) files are listed."""
    plugins = finder.Plugins(
        checkers=finder.Checkers(
            tree=[], logical_line=[], physical_line=[],
        ),
        reporters={},
        disabled=[],
    )

    info = debug.information(
        "9001",
        plugins,
        config_file="/project/.flake8",
        extra_config_files=["/shared/base.cfg", "/overrides.cfg"],
    )
    assert info["config"] == {
        "path": "/project/.flake8",
        "extra": ["/shared/base.cfg", "/overrides.cfg"],
    }


def test_debug_information_no_config_found():
    """When no config is discovered, path is None and extra is empty."""
    plugins = finder.Plugins(
        checkers=finder.Checkers(
            tree=[], logical_line=[], physical_line=[],
        ),
        reporters={},
        disabled=[],
    )

    info = debug.information("9001", plugins)
    assert info["config"]["path"] is None
    assert info["config"]["extra"] == []
