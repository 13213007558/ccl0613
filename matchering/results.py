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
import soundfile as sf

from .template import TemplateRenderer, PathSafety


class Result:
    """Specifies an output file for the mastering result.

    Either ``file`` (explicit path) or ``template`` (auto-generated name) must
    be provided, but not both.

    Args:
        file: Explicit output file path. Mutually exclusive with ``template``.
        subtype: Audio subtype, e.g. ``"PCM_16"``, ``"PCM_24"``.
        use_limiter: Whether to apply the brickwall limiter.
        normalize: Whether to normalize the output.
        template: Filename template using ``{target}``, ``{reference}``,
            ``{subtype}``, ``{ext}`` variables. Mutually exclusive with ``file``.
        output_dir: Directory for template-based output. Defaults to the
            target file's directory when not set.
    """

    def __init__(
        self,
        file: str = None,
        subtype: str = "PCM_16",
        use_limiter: bool = True,
        normalize: bool = True,
        *,
        template: str = None,
        output_dir: str = None,
    ):
        if file is None and template is None:
            raise ValueError("Either 'file' or 'template' must be provided")
        if file is not None and template is not None:
            raise ValueError("Cannot specify both 'file' and 'template'")

        self._file = file
        self._template = template
        self._output_dir = output_dir
        self._resolved_file = None
        self.subtype = subtype
        self.use_limiter = use_limiter
        self.normalize = normalize

        # Eager validation only when file is explicit
        if file is not None:
            self._validate_format(file, subtype)

    @property
    def file(self) -> str:
        """The resolved output file path.

        Raises:
            RuntimeError: If this is a template-based Result that has not been
                resolved yet via :meth:`resolve`.
        """
        if self._file is not None:
            return self._file
        if self._resolved_file is None:
            raise RuntimeError(
                "Template has not been resolved. "
                "Call Result.resolve() with target/reference paths first."
            )
        return self._resolved_file

    @file.setter
    def file(self, value: str):
        self._file = value

    @property
    def is_template(self) -> bool:
        """Whether this Result uses a template instead of an explicit file path."""
        return self._template is not None

    def resolve(self, target_path: str, reference_path: str, format_ext: str) -> None:
        """Resolve the template into a concrete file path.

        Called internally by :func:`process` once target/reference paths are known.

        Args:
            target_path: Original target audio file path.
            reference_path: Original reference audio file path.
            format_ext: Canonical file extension for the result's format
                (e.g. ``"wav"``).
        """
        if not self.is_template:
            return

        renderer = TemplateRenderer(
            target_path=target_path,
            reference_path=reference_path,
        )
        rendered = renderer.render(
            self._template, subtype=self.subtype, ext=format_ext
        )
        sanitized = PathSafety.sanitize(rendered)
        final_name = PathSafety.ensure_ext(sanitized, format_ext)

        # Determine output directory
        out_dir = self._output_dir or os.path.dirname(
            os.path.abspath(target_path)
        )

        self._resolved_file = os.path.join(out_dir, final_name)
        self._file = self._resolved_file

        # Now validate format
        self._validate_format(self._file, self.subtype)

    @staticmethod
    def _validate_format(file: str, subtype: str):
        _, file_ext = os.path.splitext(file)
        file_ext = file_ext[1:].upper()
        if not file_ext:
            raise TypeError("File has no extension")
        if not sf.check_format(file_ext):
            raise TypeError(f"{file_ext} format is not supported")
        if not sf.check_format(file_ext, subtype):
            raise TypeError(f"{file_ext} format does not have {subtype} subtype")


def pcm16(file: str = None, *, template: str = None, output_dir: str = None) -> Result:
    return Result(
        file=file, subtype="PCM_16", template=template, output_dir=output_dir
    )


def pcm24(file: str = None, *, template: str = None, output_dir: str = None) -> Result:
    return Result(
        file=file, subtype="PCM_24", template=template, output_dir=output_dir
    )
