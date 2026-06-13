from __future__ import annotations

import argparse
import importlib.metadata
from unittest import mock

from flake8.main import debug
from flake8.plugins import finder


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


def _plugins(*, tree=(), disabled=()):
    return finder.Plugins(
        checkers=finder.Checkers(
            tree=list(tree),
            logical_line=[],
            physical_line=[],
        ),
        reporters={},
        disabled=list(disabled),
    )


def _options(*, isolated=False, config=None, append_config=None):
    return argparse.Namespace(
        isolated=isolated,
        config=config,
        append_config=list(append_config or ()),
    )


def test_debug_information():
    plugins = _plugins(
        tree=[
            _plugin("pkg1", "1.2.3", "X1"),
            _plugin("pkg1", "1.2.3", "X2"),
            _plugin("pkg2", "4.5.6", "X3"),
        ],
    )

    with mock.patch.object(
        debug.config, "_find_config_file", return_value=None,
    ):
        info = debug.information("9001", plugins, _options())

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
        "security": {
            "disabled_plugins": [],
            "config": {
                "isolated": False,
                "specified": None,
                "discovered": None,
                "extra": [],
            },
        },
    }


def test_debug_information_lists_disabled_plugins():
    # intentionally unsorted to exercise deterministic ordering
    plugins = _plugins(
        disabled=[
            _plugin("pkg2", "4.5.6", "B1"),
            _plugin("pkg1", "1.2.3", "A2"),
            _plugin("pkg1", "1.2.3", "A1"),
        ],
    )

    with mock.patch.object(
        debug.config, "_find_config_file", return_value=None,
    ):
        info = debug.information("9001", plugins, _options())

    assert info["security"]["disabled_plugins"] == [
        {"plugin": "pkg1", "version": "1.2.3", "name": "A1"},
        {"plugin": "pkg1", "version": "1.2.3", "name": "A2"},
        {"plugin": "pkg2", "version": "4.5.6", "name": "B1"},
    ]


def test_debug_information_config_isolated_skips_discovery():
    with mock.patch.object(
        debug.config, "_find_config_file",
    ) as find_config:
        info = debug.information(
            "9001", _plugins(), _options(isolated=True, config="ignored.cfg"),
        )

    find_config.assert_not_called()
    assert info["security"]["config"] == {
        "isolated": True,
        "specified": None,
        "discovered": None,
        "extra": [],
    }


def test_debug_information_config_specified_skips_discovery():
    with mock.patch.object(
        debug.config, "_find_config_file",
    ) as find_config:
        info = debug.information(
            "9001", _plugins(), _options(config="custom.cfg"),
        )

    find_config.assert_not_called()
    assert info["security"]["config"] == {
        "isolated": False,
        "specified": "custom.cfg",
        "discovered": None,
        "extra": [],
    }


def test_debug_information_config_discovered():
    with mock.patch.object(
        debug.config, "_find_config_file", return_value="/proj/.flake8",
    ) as find_config:
        info = debug.information("9001", _plugins(), _options())

    assert find_config.call_count == 1
    assert info["security"]["config"] == {
        "isolated": False,
        "specified": None,
        "discovered": "/proj/.flake8",
        "extra": [],
    }


def test_debug_information_config_lists_extra():
    with mock.patch.object(
        debug.config, "_find_config_file", return_value=None,
    ):
        info = debug.information(
            "9001",
            _plugins(),
            _options(append_config=["a.cfg", "b.cfg"]),
        )

    assert info["security"]["config"]["extra"] == ["a.cfg", "b.cfg"]


def test_debug_information_config_omits_contents():
    # the config summary must only ever surface paths/flags, never the
    # parsed configuration values themselves
    with mock.patch.object(
        debug.config, "_find_config_file", return_value="/proj/setup.cfg",
    ):
        info = debug.information(
            "9001",
            _plugins(),
            _options(append_config=["extra.cfg"]),
        )

    assert set(info["security"]["config"]) == {
        "isolated",
        "specified",
        "discovered",
        "extra",
    }
    assert info["security"]["config"]["discovered"] == "/proj/setup.cfg"
