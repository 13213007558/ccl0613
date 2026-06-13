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

from dataclasses import replace

import numpy as np
from resampy import resample

from .log import Code, warning, info, debug, ModuleError
from . import Config
from .dsp import size, is_mono, is_stereo, mono_to_stereo, count_max_peaks, channel_count
from .utils import time_str
from .diagnostics import (
    Severity,
    LengthFinding,
    ChannelFinding,
    SampleRateFinding,
    ClippingFinding,
    EqualityFinding,
    CompoundFinding,
    DiagnosticResult,
    PairDiagnosticResult,
)


# ===================================================================
# PURE ANALYSIS FUNCTIONS -- no mutations, no exceptions, no logging
# ===================================================================


def _analyze_length(
    array: np.ndarray,
    sample_rate: int,
    max_length: int,
    min_length: int,
) -> LengthFinding:
    length = size(array)
    length_seconds = length / sample_rate
    if length > max_length:
        return LengthFinding(
            severity=Severity.ERROR,
            length_samples=length,
            min_samples=min_length,
            max_samples=max_length,
            length_seconds=length_seconds,
        )
    if length < min_length:
        return LengthFinding(
            severity=Severity.ERROR,
            length_samples=length,
            min_samples=min_length,
            max_samples=max_length,
            length_seconds=length_seconds,
        )
    return LengthFinding(
        severity=Severity.OK,
        length_samples=length,
        min_samples=min_length,
        max_samples=max_length,
        length_seconds=length_seconds,
    )


def _analyze_channels(array: np.ndarray) -> ChannelFinding:
    ch = channel_count(array) if len(array.shape) > 1 else 1
    mono = is_mono(array)
    if mono:
        return ChannelFinding(severity=Severity.INFO, channels=ch, is_mono=True)
    if not is_stereo(array):
        return ChannelFinding(severity=Severity.ERROR, channels=ch, is_mono=False)
    return ChannelFinding(severity=Severity.OK, channels=ch, is_mono=False)


def _analyze_sample_rate(
    sample_rate: int, internal_sample_rate: int
) -> SampleRateFinding:
    needs_resample = sample_rate != internal_sample_rate
    return SampleRateFinding(
        severity=Severity.OK,  # caller assigns actual severity based on target/reference
        sample_rate=sample_rate,
        internal_sample_rate=internal_sample_rate,
        needs_resample=needs_resample,
    )


def _analyze_clipping_limiting(
    array: np.ndarray,
    clipping_samples_threshold: int,
    limited_samples_threshold: int,
) -> ClippingFinding:
    max_value, max_count = count_max_peaks(array)
    if max_count > clipping_samples_threshold:
        if np.isclose(max_value, 1.0):
            return ClippingFinding(
                severity=Severity.WARNING,
                status="clipping",
                max_value=float(max_value),
                max_count=int(max_count),
                clipping_threshold=clipping_samples_threshold,
                limiting_threshold=limited_samples_threshold,
            )
        elif max_count > limited_samples_threshold:
            return ClippingFinding(
                severity=Severity.WARNING,
                status="limited",
                max_value=float(max_value),
                max_count=int(max_count),
                clipping_threshold=clipping_samples_threshold,
                limiting_threshold=limited_samples_threshold,
            )
    return ClippingFinding(
        severity=Severity.OK,
        status="clean",
        max_value=float(max_value),
        max_count=int(max_count),
        clipping_threshold=clipping_samples_threshold,
        limiting_threshold=limited_samples_threshold,
    )


def _analyze_equality(
    target: np.ndarray, reference: np.ndarray
) -> EqualityFinding:
    if target.shape == reference.shape and np.allclose(target, reference):
        return EqualityFinding(severity=Severity.ERROR, are_equal=True)
    return EqualityFinding(severity=Severity.OK, are_equal=False)


def _analyze_compound(
    target: np.ndarray,
    target_sample_rate: int,
    reference: np.ndarray,
    reference_sample_rate: int,
    internal_sample_rate: int,
    fft_size: int,
) -> CompoundFinding:
    sr_match = (
        target_sample_rate == reference_sample_rate == internal_sample_rate
    )
    ch_match = channel_count(target) == channel_count(reference) == 2
    len_ok = size(target) > fft_size and size(reference) > fft_size
    ok = sr_match and ch_match and len_ok
    return CompoundFinding(
        severity=Severity.OK if ok else Severity.ERROR,
        sample_rates_match=sr_match,
        channels_match=ch_match,
        lengths_sufficient=len_ok,
        code=None if ok else Code.ERROR_VALIDATION,
    )


# ===================================================================
# ACTION HELPERS -- translate findings into mutations / exceptions / logs
# (Preserve the EXACT behavior of the original __check_* functions)
# ===================================================================


def __check_length(
    array, sample_rate, max_length, min_length, name,
    error_code_max, error_code_min,
):
    finding = _analyze_length(array, sample_rate, max_length, min_length)
    debug(
        f"{name} audio length: {finding.length_samples} samples "
        f"({time_str(finding.length_samples, sample_rate)})"
    )
    if finding.severity == Severity.ERROR:
        code = (
            error_code_max
            if finding.length_samples > max_length
            else error_code_min
        )
        raise ModuleError(code)


def __check_channels(array, info_code_mono, error_code_not_stereo):
    finding = _analyze_channels(array)
    if finding.severity == Severity.INFO:
        info(info_code_mono)
        array = mono_to_stereo(array)
    elif finding.severity == Severity.ERROR:
        raise ModuleError(error_code_not_stereo)
    return array


def __check_sample_rate(
    array, sample_rate, required_sample_rate, name, log_handler, log_code,
):
    finding = _analyze_sample_rate(sample_rate, required_sample_rate)
    if finding.needs_resample:
        debug(
            f"Resampling {name} audio from {sample_rate} Hz "
            f"to {required_sample_rate} Hz..."
        )
        array = resample(array, sample_rate, required_sample_rate, axis=0)
        log_handler(log_code)
    return array, required_sample_rate


def __check_clipping_limiting(
    array, clipping_samples_threshold, limited_samples_threshold,
    warning_code_clipping, warning_code_limiting,
):
    finding = _analyze_clipping_limiting(
        array, clipping_samples_threshold, limited_samples_threshold
    )
    if finding.status == "clipping":
        warning(warning_code_clipping)
    elif finding.status == "limited":
        warning(warning_code_limiting)


# ===================================================================
# EXISTING PUBLIC API (unchanged external behavior)
# ===================================================================


def check(
    array: np.ndarray, sample_rate: int, config: Config, name: str
) -> (np.ndarray, int):
    name = name.upper()

    __check_length(
        array,
        sample_rate,
        config.max_length * sample_rate,
        config.fft_size * sample_rate // config.internal_sample_rate,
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
            config.clipping_samples_threshold,
            config.limited_samples_threshold,
            Code.WARNING_TARGET_IS_CLIPPING,
            Code.WARNING_TARGET_LIMITER_IS_APPLIED,
        )

    return array, sample_rate


def check_equality(target: np.ndarray, reference: np.ndarray) -> None:
    if target.shape == reference.shape and np.allclose(target, reference):
        raise ModuleError(Code.ERROR_TARGET_EQUALS_REFERENCE)


# ===================================================================
# PUBLIC DIAGNOSTIC API -- non-destructive, never raises
# ===================================================================


def diagnose(
    array: np.ndarray,
    sample_rate: int,
    config: Config = None,
    name: str = "target",
) -> DiagnosticResult:
    """Non-destructive audio diagnostics. Does NOT modify the array.

    Returns a machine-readable :class:`DiagnosticResult` describing what
    :func:`check` would do to this audio -- without mutating or raising.
    """
    if config is None:
        config = Config()

    name_upper = name.upper()
    is_target = name_upper == "TARGET"

    # --- Length ---
    max_len = config.max_length * sample_rate
    min_len = config.fft_size * sample_rate // config.internal_sample_rate
    length_finding = _analyze_length(array, sample_rate, max_len, min_len)
    if length_finding.severity == Severity.ERROR:
        if length_finding.length_samples > max_len:
            code = (
                Code.ERROR_TARGET_LENGTH_IS_EXCEEDED
                if is_target
                else Code.ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED
            )
        else:
            code = (
                Code.ERROR_TARGET_LENGTH_IS_TOO_SMALL
                if is_target
                else Code.ERROR_REFERENCE_LENGTH_LENGTH_TOO_SMALL
            )
        length_finding = replace(length_finding, code=code)

    # --- Channels ---
    channel_finding = _analyze_channels(array)
    if channel_finding.severity == Severity.INFO:
        code = Code.INFO_TARGET_IS_MONO if is_target else Code.INFO_REFERENCE_IS_MONO
        channel_finding = replace(channel_finding, code=code)
    elif channel_finding.severity == Severity.ERROR:
        code = (
            Code.ERROR_TARGET_NUM_OF_CHANNELS_IS_EXCEEDED
            if is_target
            else Code.ERROR_REFERENCE_NUM_OF_CHANNELS_IS_EXCEEDED
        )
        channel_finding = replace(channel_finding, code=code)

    # --- Sample Rate ---
    sr_finding = _analyze_sample_rate(sample_rate, config.internal_sample_rate)
    if sr_finding.needs_resample:
        code = (
            Code.WARNING_TARGET_IS_RESAMPLED
            if is_target
            else Code.INFO_REFERENCE_IS_RESAMPLED
        )
        sev = Severity.WARNING if is_target else Severity.INFO
        sr_finding = replace(sr_finding, code=code, severity=sev)

    # --- Clipping (target only) ---
    if is_target:
        clip_finding = _analyze_clipping_limiting(
            array,
            config.clipping_samples_threshold,
            config.limited_samples_threshold,
        )
        if clip_finding.status == "clipping":
            clip_finding = replace(
                clip_finding, code=Code.WARNING_TARGET_IS_CLIPPING
            )
        elif clip_finding.status == "limited":
            clip_finding = replace(
                clip_finding, code=Code.WARNING_TARGET_LIMITER_IS_APPLIED
            )
    else:
        clip_finding = ClippingFinding(
            severity=Severity.OK,
            status="not_target",
        )

    return DiagnosticResult(
        length=length_finding,
        channels=channel_finding,
        sample_rate=sr_finding,
        clipping=clip_finding,
    )


def diagnose_pair(
    target: np.ndarray,
    target_sample_rate: int,
    reference: np.ndarray,
    reference_sample_rate: int,
    config: Config = None,
    allow_equality: bool = False,
) -> PairDiagnosticResult:
    """Combined diagnostics for target + reference."""
    if config is None:
        config = Config()

    target_diag = diagnose(target, target_sample_rate, config, "target")
    reference_diag = diagnose(reference, reference_sample_rate, config, "reference")

    # Equality check
    if not allow_equality:
        eq_finding = _analyze_equality(target, reference)
        if eq_finding.severity == Severity.ERROR:
            eq_finding = replace(
                eq_finding, code=Code.ERROR_TARGET_EQUALS_REFERENCE
            )
    else:
        eq_finding = EqualityFinding(severity=Severity.OK, are_equal=False)

    # Compound validation (mirrors core.py final sanity check)
    compound_finding = _analyze_compound(
        target,
        target_sample_rate,
        reference,
        reference_sample_rate,
        config.internal_sample_rate,
        config.fft_size,
    )

    return PairDiagnosticResult(
        target=target_diag,
        reference=reference_diag,
        equality=eq_finding,
        compound=compound_finding,
    )
