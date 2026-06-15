# -*- coding: utf-8 -*-

"""
Matchering - Audio Matching and Mastering Python Library
Copyright (C) 2016-2022 Sergree

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

import os
import re
import string


class TemplateRenderer:
    """Renders filename templates using Python str.format() with safe variables.

    Allowed template variables:
        {target}    - target filename stem (no extension)
        {reference} - reference filename stem (no extension)
        {subtype}   - audio subtype, lowercased (e.g. "pcm_16")
        {ext}       - file extension, lowercased (e.g. "wav")
    """

    ALLOWED_VARS = {"target", "reference", "subtype", "ext"}

    def __init__(self, target_path: str, reference_path: str):
        self._variables = {
            "target": self._stem(target_path),
            "reference": self._stem(reference_path),
        }

    @staticmethod
    def _stem(path: str) -> str:
        """Extract filename without extension from a path."""
        return os.path.splitext(os.path.basename(path))[0]

    def render(self, template: str, *, subtype: str, ext: str) -> str:
        """Render a template string into a filename.

        Args:
            template: e.g. "{target}_{subtype}.{ext}"
            subtype: e.g. "PCM_16"
            ext: e.g. "wav"

        Returns:
            Rendered filename string (not a full path).

        Raises:
            ValueError: If template contains unknown variables.
        """
        variables = {
            **self._variables,
            "subtype": subtype.lower(),
            "ext": ext.lower().lstrip("."),
        }

        fmt = string.Formatter()
        for _, field_name, _, _ in fmt.parse(template):
            if field_name is not None and field_name not in self.ALLOWED_VARS:
                raise ValueError(
                    f"Unknown template variable '{{{field_name}}}'. "
                    f"Allowed: {', '.join(sorted(self.ALLOWED_VARS))}"
                )

        return template.format(**variables)


class PathSafety:
    """Sanitizes rendered filenames to prevent directory traversal and unsafe characters."""

    @staticmethod
    def sanitize(filename: str) -> str:
        """Strip path separators, traversal sequences, and dangerous characters.

        Returns only the base filename component — never a path.

        Raises:
            ValueError: If filename becomes empty after sanitization.
        """
        # Take only the basename — strips any directory components
        filename = os.path.basename(filename)

        # Remove backslashes (Windows-style traversal)
        filename = filename.replace("\\", "")

        # Collapse consecutive dots (prevent traversal like "..")
        filename = re.sub(r"\.{2,}", ".", filename)

        # Strip null bytes
        filename = filename.replace("\x00", "")

        # Replace unsafe characters with underscores
        # Keep: alphanumeric, hyphens, underscores, dots, spaces
        filename = re.sub(r"[^\w\s.\-]", "_", filename)

        # Collapse multiple spaces
        filename = re.sub(r"  +", " ", filename)

        # Strip leading/trailing spaces and dots
        filename = filename.strip(". ")

        if not filename:
            raise ValueError(
                "Template rendered to an empty or fully sanitized filename"
            )

        return filename

    @staticmethod
    def ensure_ext(filename: str, ext: str) -> str:
        """Ensure filename has the correct extension without doubling.

        Args:
            filename: The filename to check.
            ext: The desired extension (without leading dot).

        Returns:
            Filename with exactly one correct extension.
        """
        ext = ext.lower().lstrip(".")
        current_ext = os.path.splitext(filename)[1].lower().lstrip(".")

        if current_ext == ext:
            # Already has the correct extension — no doubling
            return filename

        if current_ext:
            # Has a different extension — return as-is (format validator will catch)
            return filename

        # No extension — append one
        return f"{filename}.{ext}"
