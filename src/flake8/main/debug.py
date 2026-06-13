"""Module containing the logic for our debugging logic."""
from __future__ import annotations

import platform
from typing import Any

from flake8.plugins.finder import Plugins


def information(version: str, plugins: Plugins) -> dict[str, Any]:
    """Generate the information to be printed for the bug report."""
    plugin_info = sorted(
        (
            {
                "plugin": loaded.plugin.package,
                "version": loaded.plugin.version,
                "entry_point": loaded.entry_name,
                "parameters": {
                    param: {"required": required}
                    for param, required in sorted(
                        loaded.parameters.items()
                    )
                },
            }
            for loaded in plugins.all_plugins()
            if loaded.plugin.package not in {"flake8", "local"}
        ),
        key=lambda p: (p["plugin"], p["version"], p["entry_point"]),
    )

    # deduplicate (same package+version+entry_point may appear from
    # multiple yield paths in all_plugins)
    seen: set[tuple[str, str, str]] = set()
    deduped = []
    for entry in plugin_info:
        key = (entry["plugin"], entry["version"], entry["entry_point"])
        if key not in seen:
            seen.add(key)
            deduped.append(entry)

    return {
        "version": version,
        "plugins": deduped,
        "platform": {
            "python_implementation": platform.python_implementation(),
            "python_version": platform.python_version(),
            "system": platform.system(),
        },
    }
