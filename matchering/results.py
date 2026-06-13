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
import soundfile as sf


# Placeholders that may be referenced inside a filename template.
_TEMPLATE_FIELDS = ("target", "reference", "subtype", "use_limiter", "normalize")


def _check_format(file_ext: str, subtype: str) -> None:
    if not sf.check_format(file_ext):
        raise TypeError(f"{file_ext} format is not supported")
    if not sf.check_format(file_ext, subtype):
        raise TypeError(f"{file_ext} format does not have {subtype} subtype")


def _extension_of(name: str) -> str:
    _, file_ext = os.path.splitext(name)
    return file_ext[1:].upper()


def _literal_extension(template: str):
    """Return the uppercased extension of a template when it is a literal
    (placeholder-free) suffix, otherwise None.

    A template must end with a real extension because the dynamic parts
    (target/reference) only contribute file *stems* - they never bring an
    extension of their own.
    """
    _, file_ext = os.path.splitext(template)
    if not file_ext or "{" in file_ext or "}" in file_ext:
        return None
    return file_ext[1:].upper()


def _sanitize_component(value: str) -> str:
    """Turn an arbitrary target/reference path into a safe filename fragment.

    Only the base name's stem is kept, so directory components and the source
    extension can never leak into (or duplicate within) the output name. Path
    separators and traversal sequences are neutralized so an untrusted source
    name cannot escape the directory chosen by the template author. Spaces are
    intentionally preserved, since they are valid and common in track names.
    """
    base = os.path.basename(str(value))
    stem, _ = os.path.splitext(base)
    stem = stem.replace("\x00", "")
    stem = re.sub(r"[\\/]", "_", stem)
    stem = stem.replace("..", "_")
    stem = stem.strip().strip(".")
    return stem


def _collapse_duplicate_ext(path: str) -> str:
    """Collapse a repeated trailing extension, e.g. 'a.wav.wav' -> 'a.wav'."""
    while True:
        root, ext = os.path.splitext(path)
        if not ext:
            break
        root_inner, ext_inner = os.path.splitext(root)
        if ext_inner and ext_inner.lower() == ext.lower():
            path = root_inner + ext
        else:
            break
    return path


class Result:
    def __init__(
        self,
        file: str = None,
        subtype: str = None,
        use_limiter: bool = True,
        normalize: bool = True,
        *,
        filename_template: str = None,
    ):
        if (file is None) == (filename_template is None):
            raise ValueError(
                "Provide exactly one of 'file' or 'filename_template'"
            )
        if subtype is None:
            raise TypeError("subtype is required")

        self.file = file
        self.filename_template = filename_template
        self.subtype = subtype
        self.use_limiter = use_limiter
        self.normalize = normalize

        if file is not None:
            _check_format(_extension_of(file), subtype)
        else:
            file_ext = _literal_extension(filename_template)
            if file_ext is None:
                raise ValueError(
                    "filename_template must end with a literal file extension, "
                    "e.g. '{target}_master.wav'"
                )
            _check_format(file_ext, subtype)

    def resolve_file(self, target: str = None, reference: str = None) -> str:
        """Return the concrete output path for this result.

        Explicit-file results return their configured path unchanged. Template
        results substitute the placeholders with sanitized values derived from
        the target/reference paths and this result's attributes, then collapse
        any duplicated trailing extension.
        """
        if self.file is not None:
            return self.file

        values = {
            "target": _sanitize_component(target) if target is not None else "",
            "reference": (
                _sanitize_component(reference) if reference is not None else ""
            ),
            "subtype": self.subtype,
            "use_limiter": self.use_limiter,
            "normalize": self.normalize,
        }
        try:
            resolved = self.filename_template.format(**values)
        except (KeyError, IndexError) as error:
            raise KeyError(
                f"Unknown placeholder {error} in filename_template; "
                f"available placeholders: {', '.join(_TEMPLATE_FIELDS)}"
            )
        return _collapse_duplicate_ext(resolved)


def pcm16(file: str) -> Result:
    return Result(file, "PCM_16")


def pcm24(file: str) -> Result:
    return Result(file, "PCM_24")
