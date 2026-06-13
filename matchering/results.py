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


def delivery_results(file: str) -> list:
    """
    Common delivery package: three results for typical mastering outputs.

    Returns a list of Result objects ready to pass to ``mg.process``:

    * 16-bit master — limiter on, normalized (industry-standard delivery)
    * 24-bit no-limiter, normalized — for further processing or archiving
    * 32-bit float no-limiter, non-normalized — raw headroom, can exceed 0 dB

    The function derives output filenames from *file* by replacing the extension
    with descriptive suffixes (``_16bit_master.wav``, ``_24bit_nolimiter.wav``,
    ``_32bit_float_raw.wav``).

    Example::

        import matchering as mg
        mg.process(
            target="my_song.wav",
            reference="ref.wav",
            results=mg.delivery_results("my_song.wav"),
        )

    Args:
        file: Base output path. The stem is kept; the extension is replaced.

    Returns:
        A list of three :class:`Result` instances.
    """
    stem, _ = os.path.splitext(file)
    return [
        # 16-bit master: limiter + normalize (standard delivery)
        Result(stem + "_16bit_master.wav", "PCM_16"),
        # 24-bit no-limiter, normalized (for archiving or further processing)
        Result(stem + "_24bit_nolimiter.wav", "PCM_24", use_limiter=False, normalize=True),
        # 32-bit float no-limiter, non-normalized (raw, can exceed 0 dB)
        Result(stem + "_32bit_float_raw.wav", "FLOAT", use_limiter=False, normalize=False),
    ]
