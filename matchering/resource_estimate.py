# -*- coding: utf-8 -*-

"""
Matchering - Audio Matching and Mastering Python Library
Copyright (C) 2016-2022 Sergree

Resource estimation helper for pre-flight capacity checks.

This module provides a *pure* function that estimates approximate memory
consumption and processing scale **before** any audio is loaded or
processed.  It is intentionally conservative: the numbers are upper-bound
approximations suitable for queue-management decisions (accept / reject /
defer), not precise benchmarks.

All arithmetic mirrors the same ``max_length``, ``max_piece_size``, and
``preview_*`` settings that the real pipeline honours, so the estimates
stay consistent with what :func:`matchering.process` would actually do.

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
from .defaults import Config

# ---------------------------------------------------------------------------
# Constants derived from reading the processing pipeline
# ---------------------------------------------------------------------------

# Bytes per sample per channel (numpy float64, used throughout the pipeline).
_BYTES_PER_SAMPLE = 8

# Pipeline peak-memory multiplier.
#
# During :func:`matchering.stages.main` the following arrays coexist at
# various points (N = total samples per *stereo* track at
# ``internal_sample_rate``):
#
# * **Loading / checking** -- two stereo tracks: 2 * N * 2 * 8 = 32 N bytes.
#   Resampling briefly doubles one track (old + new): +16 N.
# * **__match_levels** -- ``lr_to_ms`` creates mid + side per track
#   (32 N for both), loudest-piece subsets (~16 N), unfold views: ~48 N.
# * **__match_frequencies** -- ``signal.fftconvolve`` allocates padded
#   complex spectra for mid and side: ~16-32 N of temporaries.
# * **__correct_levels** -- iterative clip + RMS, ~24 N + scratch.
# * **__finalize** -- up to three result variants (48 N) plus brickwall
#   limiter envelope arrays (~16 N): ~64 N.
#
# The highest concurrent footprint is roughly 4 track-equivalents.  We
# round up to **6** to cover Python object overhead, numpy scratch space,
# and the resampling transient, giving a conservative but not absurd
# upper bound.
_PEAK_TRACK_MULTIPLIER = 6

# Extra memory attributed to preview generation.  The preview creator
# uses strided views (zero-copy) for the sliding window, but allocates
# ``batch_rms`` arrays (one float per window position per track) and
# copies the single loudest piece.  Modelled as one additional track
# equivalent.
_PREVIEW_EXTRA_TRACKS = 1


@dataclass(frozen=True)
class ResourceEstimate:
    """Result of :func:`estimate_resources`.

    All byte values are *approximate upper bounds* for the full
    :func:`matchering.process` pipeline under the given ``Config``.

    Attributes:
        peak_memory_bytes:
            Estimated peak RAM for the entire ``process()`` call
            (loading, checking, matching, finalising, and optionally
            preview generation).  Expressed in bytes.
        processing_weight:
            Dimensionless score proportional to total computational
            effort.  Computed as ``num_samples * (1 + num_pieces)``
            where *num_pieces* reflects the number of analysis
            divisions -- more pieces means more RMS passes, STFT
            windows, and correction iterations.  Useful for *relative*
            comparison between jobs; **not** wall-clock seconds.
        num_pieces:
            Number of analysis divisions the audio will be split into
            (mirrors ``match_levels.__calculate_piece_sizes``).
        duration_capped:
            ``True`` when *duration_seconds* exceeds ``config.max_length``
            and was therefore clamped.  A capped estimate may
            under-represent the real cost if the server decides to
            split the file into parts.
        will_resample:
            ``True`` when *sample_rate* differs from
            ``config.internal_sample_rate``, meaning the checker will
            invoke ``resampy.resample`` (briefly doubling the track
            buffer during conversion).
        preview_included:
            ``True`` when *include_preview* was set, meaning the
            estimate accounts for the extra sliding-window RMS and
            loudest-piece copy performed by ``preview_creator``.
    """

    peak_memory_bytes: int
    processing_weight: int
    num_pieces: int
    duration_capped: bool
    will_resample: bool
    preview_included: bool


def estimate_resources(
    duration_seconds: float,
    sample_rate: int,
    channels: int,
    config: Config,
    *,
    include_preview: bool = False,
) -> ResourceEstimate:
    """Estimate memory and processing scale for a Matchering job.

    This is a **pure function**: it performs no I/O, allocates no audio
    buffers, and has no side-effects.  It is safe to call from a queue
    manager, a REST endpoint, or a unit test.

    The estimate mirrors the same ``max_length``, ``max_piece_size``,
    and ``preview_*`` settings that :func:`matchering.process` honours,
    so the numbers are consistent with what the real pipeline will do.

    Args:
        duration_seconds:
            Duration of the **longer** audio file (typically the
            target).  Must be non-negative.
        sample_rate:
            Sample rate of the source file **before** any internal
            resampling.
        channels:
            Number of audio channels in the source file.  Mono (1) is
            internally up-mixed to stereo by the checker; values above
            2 are rejected by the pipeline but are accepted here and
            treated as 2 for a conservative estimate.
        config:
            The :class:`~matchering.Config` that will be passed to
            :func:`~matchering.process`.
        include_preview:
            Whether to account for preview generation in the memory
            estimate.  Defaults to ``False``.

    Returns:
        A :class:`ResourceEstimate` with approximate upper-bound
        values.

    Raises:
        ValueError:
            If *duration_seconds* is negative, or *sample_rate* /
            *channels* are not positive integers.
    """
    # --- input validation ---------------------------------------------------
    if duration_seconds < 0:
        raise ValueError("duration_seconds must be non-negative")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be a positive integer")
    if channels <= 0:
        raise ValueError("channels must be a positive integer")

    # --- degenerate case: zero-length audio ---------------------------------
    if duration_seconds == 0:
        return ResourceEstimate(
            peak_memory_bytes=0,
            processing_weight=0,
            num_pieces=0,
            duration_capped=False,
            will_resample=sample_rate != config.internal_sample_rate,
            preview_included=include_preview,
        )

    # --- effective duration (capped by config.max_length) -------------------
    effective_duration = min(duration_seconds, config.max_length)
    duration_capped = duration_seconds > config.max_length

    # --- resampling decision ------------------------------------------------
    will_resample = sample_rate != config.internal_sample_rate

    # --- number of samples at internal_sample_rate (always stereo) ----------
    # After the checker, every track is stereo at internal_sample_rate.
    num_samples = int(math.ceil(effective_duration * config.internal_sample_rate))

    # --- number of analysis pieces ------------------------------------------
    # Mirrors match_levels.__calculate_piece_sizes:
    #   divisions = int(num_samples / max_piece_size) + 1
    # where config.max_piece_size is already in *samples* (set at Config init).
    piece_size_samples = int(config.max_piece_size)
    num_pieces = num_samples // piece_size_samples + 1 if num_samples > 0 else 0

    # --- base track memory (one stereo track, float64) ----------------------
    track_bytes = num_samples * 2 * _BYTES_PER_SAMPLE

    # --- peak memory --------------------------------------------------------
    # Two tracks (target + reference) with peak multiplier for pipeline
    # overhead (see _PEAK_TRACK_MULTIPLIER rationale above).
    peak_tracks = 2 * _PEAK_TRACK_MULTIPLIER
    if will_resample:
        # resampy briefly holds old + new arrays for one track
        peak_tracks += 1
    if include_preview:
        peak_tracks += _PREVIEW_EXTRA_TRACKS

    peak_memory_bytes = int(track_bytes * peak_tracks)

    # --- processing weight --------------------------------------------------
    # Proportional to total work: sample count scaled by number of analysis
    # divisions (more pieces = more RMS / STFT / correction passes).
    processing_weight = num_samples * (1 + num_pieces)

    return ResourceEstimate(
        peak_memory_bytes=peak_memory_bytes,
        processing_weight=processing_weight,
        num_pieces=num_pieces,
        duration_capped=duration_capped,
        will_resample=will_resample,
        preview_included=include_preview,
    )
