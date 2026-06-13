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

from .summary import AudioSummary


class Result:
    def __init__(
        self,
        file: str,
        subtype: str,
        use_limiter: bool = True,
        normalize: bool = True,
        get_summary: bool = False,
    ):
        """Describes an output file that :func:`process` should export.

        Args:
            file:         Destination path. The extension decides the container
                          format (``.wav``, ``.flac``, ``.aiff``, …).
            subtype:      soundfile subtype string (e.g. ``"PCM_16"``).
            use_limiter:  If ``True`` the brick-wall limiter variant is written.
            normalize:    Only used when *use_limiter* is ``False``; normalizes
                          the no-limiter variant to the configured threshold.
            get_summary:  If ``True``, :attr:`summary` is populated with an
                          :class:`AudioSummary` after the file has been written.
                          No additional disk I/O is performed — the metrics are
                          computed from the in-memory audio buffer.
        """
        _, file_ext = os.path.splitext(file)
        file_ext = file_ext[1:].upper()
        if not sf.check_format(file_ext):
            raise TypeError(f"{file_ext} format is not supported")
        if not sf.check_format(file_ext, subtype):
            raise TypeError(f"{file_ext} format does not have {subtype} subtype")
        self.file = file
        self.subtype = subtype
        self.use_limiter = use_limiter
        self.normalize = normalize
        self.get_summary = get_summary
        self.summary: AudioSummary = None  # type: ignore[assignment]


def pcm16(file: str, get_summary: bool = False) -> Result:
    return Result(file, "PCM_16", get_summary=get_summary)


def pcm24(file: str, get_summary: bool = False) -> Result:
    return Result(file, "PCM_24", get_summary=get_summary)
