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

import math
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class AudioSummary:
    """Read-only snapshot of an exported audio file's key metrics.

    All level values are expressed as linear amplitudes (0.0 – 1.0+) unless
    the field name ends with ``_db``, in which case they are dBFS.

    Attributes:
        file:           Absolute or relative path that was written to disk.
        subtype:        soundfile subtype used for the export (e.g. ``"PCM_16"``).
        sample_rate:    Sample rate in Hz.
        length:         Number of sample frames.
        peak:           Maximum absolute sample value (linear).
        peak_db:        Maximum absolute sample value in dBFS.
        rms:            Overall RMS across all channels (linear).
        rms_db:         Overall RMS in dBFS.
        max_peak_count: Number of sample frames whose absolute value equals
                        the peak (within floating-point tolerance).
    """

    file: str
    subtype: str
    sample_rate: int
    length: int
    peak: float
    peak_db: float
    rms: float
    rms_db: float
    max_peak_count: int

    @staticmethod
    def _to_db(value: float) -> float:
        """Convert a linear amplitude to dBFS, clamping silence to -inf."""
        if value <= 0.0:
            return float("-inf")
        return 20.0 * math.log10(value)
