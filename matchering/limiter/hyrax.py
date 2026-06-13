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
from dataclasses import dataclass, field
from scipy import signal
from scipy.ndimage.filters import maximum_filter1d

from .. import Config
from ..log import debug
from ..dsp import rectify, flip, max_mix
from ..utils import make_odd, ms_to_samples


@dataclass
class LimitReport:
    """Analysis report returned by :func:`limit` when ``analyze=True``.

    Attributes:
        triggered: Whether the limiter actually modified the signal.
        max_reduction_db: Maximum gain reduction in dB (non-negative).
        max_reduction_linear: Minimum linear gain applied (0..1).
        reduction_ranges: ``(start, end)`` sample index pairs where gain
            reduction exceeds *analysis_threshold_db*.
        analysis_threshold_db: The dB threshold used to delineate
            "significant" reduction regions.
    """

    triggered: bool = False
    max_reduction_db: float = 0.0
    max_reduction_linear: float = 1.0
    reduction_ranges: list = field(default_factory=list)
    analysis_threshold_db: float = 0.1


def _build_report(
    gain: np.ndarray,
    sample_rate: int,
    analysis_threshold_db: float = 0.1,
) -> LimitReport:
    """Build a :class:`LimitReport` from the final linear gain envelope.

    *gain* is a 1-D array of linear gain values (1.0 = no reduction).
    This function is purely read-only and must never alter the audio path.
    """
    min_gain = float(np.min(gain))

    if min_gain >= 1.0 - 1e-9:
        return LimitReport()

    max_reduction_db = float(-20.0 * np.log10(max(min_gain, 1e-12)))

    # Find contiguous regions where reduction exceeds the threshold
    threshold_linear = 10.0 ** (-analysis_threshold_db / 20.0)
    reduced_mask = gain < threshold_linear
    indices = np.flatnonzero(reduced_mask)

    reduction_ranges: list = []
    if len(indices) > 0:
        split_points = np.flatnonzero(np.diff(indices) > 1)
        starts = np.concatenate(([indices[0]], indices[split_points + 1]))
        ends = np.concatenate((indices[split_points], [indices[-1]]))
        for s, e in zip(starts, ends):
            reduction_ranges.append((int(s), int(e) + 1))

    return LimitReport(
        triggered=True,
        max_reduction_db=max_reduction_db,
        max_reduction_linear=min_gain,
        reduction_ranges=reduction_ranges,
        analysis_threshold_db=analysis_threshold_db,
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


def limit(
    array: np.ndarray,
    config: Config,
    analyze: bool = False,
) -> "np.ndarray | tuple[np.ndarray, LimitReport]":
    """Apply the Hyrax brickwall limiter.

    Parameters:
        array: Input audio as a 2-D ``(samples, channels)`` array.
        config: Matchering :class:`~matchering.Config`.
        analyze: When *True*, return ``(audio, LimitReport)`` instead of
            just *audio*.  Enabling analysis is a read-only side-channel:
            the audio output is **identical** to the ``analyze=False`` case.

    Returns:
        The limited audio array, or a ``(audio, LimitReport)`` tuple when
        *analyze* is *True*.
    """

    debug("The limiter is started. Preparing the gain envelope...")
    rectified = rectify(array, config.threshold)

    if np.all(np.isclose(rectified, 1.0)):
        debug("The limiter is not needed!")
        if analyze:
            return array, LimitReport()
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
        report = _build_report(gain, config.internal_sample_rate)
        return output, report

    return output
