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


class Result:
    def __init__(
        self, file: str, subtype: str, use_limiter: bool = True, normalize: bool = True
    ):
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


def pcm16(file: str) -> Result:
    return Result(file, "PCM_16")


def pcm24(file: str) -> Result:
    return Result(file, "PCM_24")


def common_results(
    file16: str = "master_16bit.wav",
    file24: str = "master_24bit_no_limiter.wav",
    file32: str = "master_32bit_float_no_limiter.wav",
) -> list:
    """Return the three most common deliverables as a ready-to-use results list.

    The returned list can be passed straight to ``matchering.process`` via its
    ``results`` argument. The bundle contains:

    - ``file16``: 16-bit WAV main master (limiter on, normalized).
    - ``file24``: 24-bit output, normalized, without the limiter.
    - ``file32``: 32-bit float output, non-normalized, without the limiter
      (may exceed 0 dB - feed it to an external/VST limiter).
    """
    return [
        pcm16(file16),
        Result(file24, "PCM_24", use_limiter=False, normalize=True),
        Result(file32, "FLOAT", use_limiter=False, normalize=False),
    ]
