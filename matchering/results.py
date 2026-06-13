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
import numpy as np
import soundfile as sf
from dataclasses import dataclass

from .dsp import count_max_peaks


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


@dataclass
class ResultSummary:
    """Lightweight statistics describing one exported :class:`Result`.

    The values are computed from the in-memory audio array at export time,
    so the written output file is never read back from disk.
    """

    file: str
    subtype: str
    use_limiter: bool
    normalize: bool
    peak: float
    rms: float
    max_peak_count: int

    @classmethod
    def from_result(cls, result: Result, array: np.ndarray) -> "ResultSummary":
        peak, max_peak_count = count_max_peaks(array)
        return cls(
            file=result.file,
            subtype=result.subtype,
            use_limiter=result.use_limiter,
            normalize=result.normalize,
            peak=float(peak),
            rms=float(np.sqrt(np.mean(np.square(array)))),
            max_peak_count=int(max_peak_count),
        )


def pcm16(file: str) -> Result:
    return Result(file, "PCM_16")


def pcm24(file: str) -> Result:
    return Result(file, "PCM_24")
