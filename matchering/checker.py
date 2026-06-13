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
from resampy import resample

from .log import Code, warning, info, debug, ModuleError
from . import Config
from .dsp import (
    size,
    channel_count,
    is_mono,
    is_stereo,
    mono_to_stereo,
    count_max_peaks,
)
from .utils import time_str


# ---------------------------------------------------------------------------
# Shared judgment helpers
#
# These pure functions are the single source of truth for the criteria used to
# judge an input. Both check() (the real processing path) and analyze() (the
# read-only diagnostic) call them, so the two can never drift apart. They never
# raise, log, or mutate their input.
# ---------------------------------------------------------------------------


def length_limits(sample_rate: int, config: Config) -> (int, int):
    min_length = config.fft_size * sample_rate // config.internal_sample_rate
    max_length = config.max_length * sample_rate
    return min_length, max_length


def classify_length(length: int, min_length: int, max_length: int) -> str:
    if length < min_length:
        return "too_short"
    if length > max_length:
        return "too_long"
    return "ok"


def classify_channels(array: np.ndarray) -> str:
    if is_mono(array):
        return "mono"
    if is_stereo(array):
        return "stereo"
    return "invalid"


def needs_resampling(sample_rate: int, config: Config) -> bool:
    return sample_rate != config.internal_sample_rate


def classify_clipping_limiting(max_value, max_count, config: Config) -> (bool, bool):
    clipping = limiting = False
    if max_count > config.clipping_samples_threshold:
        if np.isclose(max_value, 1.0):
            clipping = True
        elif max_count > config.limited_samples_threshold:
            limiting = True
    return clipping, limiting


def __check_sample_rate(
    array: np.ndarray,
    sample_rate: int,
    required_sample_rate: int,
    name: str,
    log_handler,
    log_code: Code,
) -> (np.ndarray, int):
    if sample_rate != required_sample_rate:
        debug(
            f"Resampling {name} audio from {sample_rate} Hz to {required_sample_rate} Hz..."
        )
        array = resample(array, sample_rate, required_sample_rate, axis=0)
        log_handler(log_code)
    return array, required_sample_rate


def __check_length(
    array: np.ndarray,
    sample_rate: int,
    max_length: int,
    min_length: int,
    name: str,
    error_code_max: Code,
    error_code_min: Code,
) -> None:
    length = size(array)
    debug(f"{name} audio length: {length} samples ({time_str(length, sample_rate)})")
    status = classify_length(length, min_length, max_length)
    if status == "too_long":
        raise ModuleError(error_code_max)
    elif status == "too_short":
        raise ModuleError(error_code_min)


def __check_channels(
    array: np.ndarray, info_code_mono: Code, error_code_not_stereo: Code
) -> np.ndarray:
    status = classify_channels(array)
    if status == "mono":
        info(info_code_mono)
        array = mono_to_stereo(array)
    elif status == "invalid":
        raise ModuleError(error_code_not_stereo)
    return array


def __check_clipping_limiting(
    array: np.ndarray,
    config: Config,
    warning_code_clipping: Code,
    warning_code_limiting: Code,
) -> None:
    max_value, max_count = count_max_peaks(array)
    clipping, limiting = classify_clipping_limiting(max_value, max_count, config)
    if clipping:
        warning(warning_code_clipping)
    elif limiting:
        warning(warning_code_limiting)


def check(
    array: np.ndarray, sample_rate: int, config: Config, name: str
) -> (np.ndarray, int):
    name = name.upper()

    min_length, max_length = length_limits(sample_rate, config)

    __check_length(
        array,
        sample_rate,
        max_length,
        min_length,
        name,
        Code.ERROR_TARGET_LENGTH_IS_EXCEEDED
        if name == "TARGET"
        else Code.ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED,
        Code.ERROR_TARGET_LENGTH_IS_TOO_SMALL
        if name == "TARGET"
        else Code.ERROR_REFERENCE_LENGTH_LENGTH_TOO_SMALL,
    )

    array = __check_channels(
        array,
        Code.INFO_TARGET_IS_MONO if name == "TARGET" else Code.INFO_REFERENCE_IS_MONO,
        Code.ERROR_TARGET_NUM_OF_CHANNELS_IS_EXCEEDED
        if name == "TARGET"
        else Code.ERROR_REFERENCE_NUM_OF_CHANNELS_IS_EXCEEDED,
    )

    array, sample_rate = __check_sample_rate(
        array,
        sample_rate,
        config.internal_sample_rate,
        name,
        warning if name == "TARGET" else info,
        Code.WARNING_TARGET_IS_RESAMPLED
        if name == "TARGET"
        else Code.INFO_REFERENCE_IS_RESAMPLED,
    )

    if name == "TARGET":
        __check_clipping_limiting(
            array,
            config,
            Code.WARNING_TARGET_IS_CLIPPING,
            Code.WARNING_TARGET_LIMITER_IS_APPLIED,
        )

    return array, sample_rate


def check_equality(target: np.ndarray, reference: np.ndarray) -> None:
    if target.shape == reference.shape and np.allclose(target, reference):
        raise ModuleError(Code.ERROR_TARGET_EQUALS_REFERENCE)


def analyze(
    array: np.ndarray, sample_rate: int, config: Config, name: str = "target"
) -> dict:
    """Return a machine-readable diagnostic of an input audio array.

    This is the read-only counterpart of ``check``. It reuses the exact same
    judgment helpers (``length_limits``, ``classify_length``,
    ``classify_channels``, ``needs_resampling``, ``classify_clipping_limiting``),
    so its verdicts can never drift from what ``check`` / ``process`` would do.
    Unlike ``check`` it has no side effects: it does not resample, convert mono
    to stereo, log, or raise. All metrics describe the input exactly as loaded,
    and every value is a native Python type so the dict is JSON-serializable.

    The ``valid`` flag answers "would this input clear the structural gates of
    ``check``?" (i.e. acceptable channel count and length). Sample-rate mismatch
    and clipping/limiting are reported but do not make an input invalid, since
    ``process`` only resamples or warns about them.
    """
    min_length, max_length = length_limits(sample_rate, config)
    length = size(array)
    channels_status = classify_channels(array)
    length_status = classify_length(length, min_length, max_length)
    max_value, max_count = count_max_peaks(array)
    clipping, limiting = classify_clipping_limiting(max_value, max_count, config)

    return {
        "name": name,
        "sample_rate": int(sample_rate),
        "channels": int(channel_count(array)),
        "length_samples": int(length),
        "length_seconds": float(length / sample_rate),
        "length_str": time_str(length, sample_rate),
        "channels_status": channels_status,
        "sample_rate_status": "needs_resampling"
        if needs_resampling(sample_rate, config)
        else "ok",
        "length_status": length_status,
        "length_limits": {
            "min_samples": int(min_length),
            "max_samples": int(max_length),
        },
        "peak_value": float(max_value),
        "peak_sample_count": int(max_count),
        "clipping": bool(clipping),
        "limiting": bool(limiting),
        "valid": channels_status != "invalid" and length_status == "ok",
    }
