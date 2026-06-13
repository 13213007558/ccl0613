"""Module containing the logic for our debugging logic."""
from __future__ import annotations

import argparse
import os.path
import platform
from typing import Any

from flake8.options import config
from flake8.plugins.finder import Plugins


def _disabled_plugins(plugins: Plugins) -> list[dict[str, str]]:
    """Summarize plugins that are installed but not enabled.

    Disabled plugins represent checks that are *not* running, which is
    useful security context when triaging a report (for example, a check
    that should have caught an issue may simply be turned off).
    """
    return [
        {
            "plugin": loaded.plugin.package,
            "version": loaded.plugin.version,
            "name": loaded.entry_name,
        }
        for loaded in sorted(
            plugins.disabled,
            key=lambda loaded: (loaded.plugin.package, loaded.entry_name),
        )
    ]


def _config_discovery(options: argparse.Namespace) -> dict[str, Any]:
    """Summarize where configuration was sourced from.

    This mirrors the decisions made by
    :func:`flake8.options.config.load_config` and reports only *which*
    files were specified or discovered -- never their contents -- so the
    bug report does not leak potentially sensitive configuration values.
    """
    specified = None
    discovered = None
    if not options.isolated:
        if options.config is not None:
            specified = options.config
        else:
            discovered = config._find_config_file(os.path.abspath("."))
    return {
        "isolated": bool(options.isolated),
        "specified": specified,
        "discovered": discovered,
        "extra": list(options.append_config),
    }


def information(
    version: str,
    plugins: Plugins,
    options: argparse.Namespace,
) -> dict[str, Any]:
    """Generate the information to be printed for the bug report."""
    versions = sorted(
        {
            (loaded.plugin.package, loaded.plugin.version)
            for loaded in plugins.all_plugins()
            if loaded.plugin.package not in {"flake8", "local"}
        },
    )
    return {
        "version": version,
        "plugins": [
            {"plugin": plugin, "version": version}
            for plugin, version in versions
        ],
        "platform": {
            "python_implementation": platform.python_implementation(),
            "python_version": platform.python_version(),
            "system": platform.system(),
        },
        "security": {
            "disabled_plugins": _disabled_plugins(plugins),
            "config": _config_discovery(options),
        },
    }
