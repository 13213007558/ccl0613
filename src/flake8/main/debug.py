"""Module containing the logic for our debugging logic."""
from __future__ import annotations

import logging
import platform
from typing import Any

from flake8 import utils
from flake8.plugins.finder import Plugins

LOG = logging.getLogger(__name__)


def information(version: str, plugins: Plugins) -> dict[str, Any]:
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
    }


def explain_per_file_ignores(filename: str, per_file_ignores: str) -> str:
    """Explain which ``per-file-ignores`` rules apply to a filename.

    This reuses the same parsing
    (:func:`flake8.utils.parse_files_to_codes_mapping`) and matching
    (:func:`flake8.utils.matches_filename`) used while running checks, so the
    explanation reflects flake8's real behavior -- in particular that only the
    single longest-matching pattern's codes are ultimately applied.
    """
    mapping = utils.parse_files_to_codes_mapping(per_file_ignores)

    lines = [f"per-file-ignores for: {filename}", ""]

    if not mapping:
        lines.append("No `per-file-ignores` rules are configured.")
        return "\n".join(lines)

    # (normalized_pattern, original_pattern, codes) for each matching rule
    matched: list[tuple[str, str, list[str]]] = []
    for pattern, codes in mapping:
        normalized = utils.normalize_path(pattern)
        if utils.matches_filename(
            filename,
            patterns=[normalized],
            log_message='"%(path)s" does %(whether)smatch a per-file-ignore',
            logger=LOG,
        ):
            matched.append((normalized, pattern, codes))

    if not matched:
        lines.append("No configured `per-file-ignores` rules match this file.")
        lines.append("")
        lines.append("Final extended ignore codes: (none)")
        return "\n".join(lines)

    # Mirror StyleGuideManager._style_guide_for: the longest matching pattern
    # wins and shadows the others.
    winner = max(range(len(matched)), key=lambda i: len(matched[i][0]))

    lines.append("Matching rules:")
    width = max(len(pattern) for _, pattern, _ in matched) + 1
    for i, (_, pattern, codes) in enumerate(matched):
        marker = "* " if i == winner else "  "
        label = f"{pattern}:".ljust(width)
        lines.append(f"  {marker}{label}  {', '.join(codes)}")
    lines.append("")
    lines.append(
        "(* = applied: flake8 uses only the longest matching pattern)",
    )
    lines.append("")
    lines.append(
        f"Final extended ignore codes: {', '.join(matched[winner][2])}",
    )
    return "\n".join(lines)
