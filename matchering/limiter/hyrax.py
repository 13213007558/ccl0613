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

import numpy as np
import math
from dataclasses import dataclass
from typing import List, Tuple, Union
from scipy import signal
from scipy.ndimage.filters import maximum_filter1d

from .. import Config
from ..log import debug
from ..dsp import rectify, flip, max_mix
from ..utils import make_odd, ms_to_samples


@dataclass
class LimiterAnalysis:
    """Optional diagnostics describing what the limiter did to a signal.

    Produced only when ``limit(..., analyze=True)`` is requested. It is derived
    purely from the final gain envelope and never influences the returned audio.

    Attributes:
        triggered: True if the limiter reduced the gain of at least one sample.
        max_gain_reduction_db: Largest gain reduction in dB, as a positive
            number (e.g. ``6.0`` means a 6 dB cut). ``0.0`` when not triggered.
        min_gain: Smallest linear gain coefficient applied, in ``(0.0, 1.0]``;
            ``1.0`` means no reduction.
        affected_ranges: Contiguous ``[start, end)`` sample-index ranges where
            the limiter reduced the gain. Empty when not triggered.
        affected_sample_count: Total number of samples whose gain was reduced.
    """

    triggered: bool
    max_gain_reduction_db: float
    min_gain: float
    affected_ranges: List[Tuple[int, int]]
    affected_sample_count: int

    @classmethod
    def not_triggered(cls) -> "LimiterAnalysis":
        return cls(
            triggered=False,
            max_gain_reduction_db=0.0,
            min_gain=1.0,
            affected_ranges=[],
            affected_sample_count=0,
        )


def __sliding_window_fast(
    array: np.ndarray, window_size: int, mode: str = "attack"
) -> np.ndarray:
    if mode == "attack":
        window_size = make_odd(window_size)
        return maximum_filter1d(array, size=(2 * window_size - 1))
    half_window_size = (window_size - 1) // 2
    array = np.pad(array, (half_window_size, 0))
    return maximum_filter1d(array, size=window_size)[:-half_window_size]


def __process_attack(array: np.ndarray, config: Config) -> (np.ndarray, np.ndarray):
    attack = ms_to_samples(config.limiter.attack, config.internal_sample_rate)

    slided_input = __sliding_window_fast(array, attack, mode="attack")

    coef = math.exp(config.limiter.attack_filter_coefficient / attack)
    b = [1 - coef]
    a = [1, -coef]
    output = signal.filtfilt(b, a, slided_input)

    return output, slided_input


def __process_release(array: np.ndarray, config: Config) -> np.ndarray:
    hold = ms_to_samples(config.limiter.hold, config.internal_sample_rate)

    slided_input = __sliding_window_fast(array, hold, mode="hold")

    b, a = signal.butter(
        config.limiter.hold_filter_order,
        config.limiter.hold_filter_coefficient,
        fs=config.internal_sample_rate,
    )
    hold_output = signal.lfilter(b, a, slided_input)

    b, a = signal.butter(
        config.limiter.release_filter_order,
        config.limiter.release_filter_coefficient / config.limiter.release,
        fs=config.internal_sample_rate,
    )
    release_output = signal.lfilter(b, a, np.maximum(slided_input, hold_output))

    return np.maximum(hold_output, release_output)


# Linear gains within this tolerance of 1.0 are treated as "no reduction" so
# that filter ringing and floating-point noise stay out of the analysis.
__ANALYSIS_EPSILON = 1e-6


def __active_ranges(active: np.ndarray) -> List[Tuple[int, int]]:
    # Turn a boolean mask into a list of contiguous [start, end) index ranges.
    padded = np.concatenate(([0], active.astype(np.int8), [0]))
    edges = np.diff(padded)
    starts = np.flatnonzero(edges == 1)
    ends = np.flatnonzero(edges == -1)
    return list(zip(starts.tolist(), ends.tolist()))


def __analyze_gain(gain: np.ndarray) -> LimiterAnalysis:
    active = gain < 1.0 - __ANALYSIS_EPSILON
    if not active.any():
        return LimiterAnalysis.not_triggered()
    min_gain = float(gain.min())
    return LimiterAnalysis(
        triggered=True,
        max_gain_reduction_db=float(-20.0 * math.log10(min_gain)),
        min_gain=min_gain,
        affected_ranges=__active_ranges(active),
        affected_sample_count=int(active.sum()),
    )


def limit(
    array: np.ndarray, config: Config, analyze: bool = False
) -> Union[np.ndarray, Tuple[np.ndarray, LimiterAnalysis]]:

    debug("The limiter is started. Preparing the gain envelope...")
    rectified = rectify(array, config.threshold)

    if np.all(np.isclose(rectified, 1.0)):
        debug("The limiter is not needed!")
        if analyze:
            return array, LimiterAnalysis.not_triggered()
        return array

    gain_hard_clip = flip(1.0 / rectified)
    debug("Modifying the gain envelope: attack stage...")
    gain_attack, gain_hard_clip_slided = __process_attack(
        np.copy(gain_hard_clip), config
    )

    debug("Modifying the gain envelope: hold / release stage...")
    gain_release = __process_release(np.copy(gain_hard_clip_slided), config)

    debug("Finalizing the gain envelope...")
    gain = flip(max_mix(gain_hard_clip, gain_attack, gain_release))

    output = array * gain[:, None]

    if analyze:
        return output, __analyze_gain(gain)

    return output
