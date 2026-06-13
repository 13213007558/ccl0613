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

from dataclasses import dataclass

from .defaults import Config

# Matchering loads audio as float64 (soundfile default) and keeps that dtype
# through the whole pipeline, so every full-resolution buffer costs 8 bytes/sample.
BYTES_PER_SAMPLE = 8

# Rough number of simultaneous full-length stereo copies held at the memory peak.
# During level matching the pipeline keeps, at the same time, the loaded target and
# reference plus their extracted mid/side channels (see matchering.stages.__match_levels
# and matchering.stage_helpers.analyze_levels), which adds up to roughly four
# stereo-sized copies. This is a deliberately coarse multiplier: the estimate is meant
# for queue admission / capacity planning, not for predicting the exact RSS.
PEAK_BUFFER_FACTOR = 4.0


@dataclass(frozen=True)
class ResourceEstimate:
    """Coarse pre-processing estimate of the scale of a Matchering run.

    All sample counts use the same units as :class:`matchering.Config`:

    * ``input_samples`` counts frames at the *source* ``sample_rate`` and is what
      :func:`matchering.checker.check` compares against ``max_length`` before any
      resampling.
    * ``processing_samples`` counts frames after resampling to
      ``config.internal_sample_rate`` -- this is the length the DSP stages actually
      operate on, and the basis for ``divisions``/``piece_size`` (``max_piece_size``)
      and the preview windows (``preview_size`` / ``preview_analysis_step``).

    The byte estimates are rough: see :data:`PEAK_BUFFER_FACTOR`.
    """

    # Echo of the (validated) inputs.
    duration_seconds: float
    sample_rate: int
    channels: int
    internal_sample_rate: int

    # Channel handling: mono is upmixed to stereo before processing.
    effective_channels: int
    channels_supported: bool

    # Lengths, in frames.
    input_samples: int
    processing_samples: int

    # Limit checks, matching matchering.checker.check.
    exceeds_max_length: bool
    below_min_length: bool

    # Level-matching piece layout, matching
    # matchering.stage_helpers.match_levels.__calculate_piece_sizes.
    divisions: int
    piece_size: int

    # Preview layout, matching matchering.dsp.strided_app_2d as used by
    # matchering.preview_creator.create_preview.
    preview_samples: int
    preview_windows: int

    # Coarse memory estimates, in bytes.
    estimated_input_bytes: int
    estimated_processing_bytes: int
    estimated_peak_bytes: int

    @property
    def within_limits(self) -> bool:
        """True when the input would pass Matchering's length and channel checks."""
        return (
            not self.exceeds_max_length
            and not self.below_min_length
            and self.channels_supported
        )


def estimate_resources(
    duration_seconds: float,
    sample_rate: int,
    channels: int,
    config: Config = Config(),
) -> ResourceEstimate:
    """Estimate the memory / processing scale of a Matchering run before queueing.

    This is a pure function: it performs only arithmetic on the given numbers and
    ``config`` and never touches the filesystem or audio data. It is intended to be
    called by a server to size or gate work *before* the audio is loaded.

    It does not try to predict wall-clock time. The returned sample counts and the
    ``exceeds_max_length`` / ``below_min_length`` flags are exact mirrors of the
    units and checks used by the real pipeline (``max_length``, ``max_piece_size``,
    and the preview settings), so callers can reject inputs that Matchering would
    later reject in :func:`matchering.checker.check`.

    :param duration_seconds: Duration of the (target) audio in seconds.
    :param sample_rate: Source sample rate of the audio in Hz.
    :param channels: Number of channels in the source audio.
    :param config: The :class:`matchering.Config` that will be used for processing.
    :raises ValueError: If ``duration_seconds``, ``sample_rate`` or ``channels`` is
        not a positive number of the expected type.
    :raises TypeError: If ``config`` is not a :class:`matchering.Config`.
    """
    if not isinstance(duration_seconds, (int, float)) or isinstance(
        duration_seconds, bool
    ):
        raise ValueError("duration_seconds must be a number")
    if duration_seconds <= 0:
        raise ValueError("duration_seconds must be positive")

    if not isinstance(sample_rate, int) or isinstance(sample_rate, bool):
        raise ValueError("sample_rate must be an integer")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")

    if not isinstance(channels, int) or isinstance(channels, bool):
        raise ValueError("channels must be an integer")
    if channels <= 0:
        raise ValueError("channels must be positive")

    if not isinstance(config, Config):
        raise TypeError("config must be a matchering.Config instance")

    duration_seconds = float(duration_seconds)
    internal_sample_rate = config.internal_sample_rate

    # Mono is upmixed to stereo (matchering.dsp.mono_to_stereo); anything other than
    # mono/stereo is rejected by matchering.checker.check.
    effective_channels = 2 if channels == 1 else channels
    channels_supported = effective_channels == 2

    # Frame counts. checker.check operates on the source-rate length; the DSP stages
    # operate on the internal-rate length after resampling.
    input_samples = int(round(duration_seconds * sample_rate))
    processing_samples = int(round(duration_seconds * internal_sample_rate))

    # Length limits, expressed exactly as in checker.check / __check_length.
    max_input_samples = config.max_length * sample_rate
    min_input_samples = config.fft_size * sample_rate // internal_sample_rate
    exceeds_max_length = input_samples > max_input_samples
    below_min_length = input_samples < min_input_samples

    # Piece layout, mirroring __calculate_piece_sizes (config.max_piece_size is
    # already stored in samples at the internal sample rate).
    divisions = int(processing_samples / config.max_piece_size) + 1
    piece_size = int(processing_samples / divisions)

    # Preview layout, mirroring strided_app_2d (config.preview_size and
    # config.preview_analysis_step are already stored in samples).
    preview_size = config.preview_size
    preview_samples = int(min(preview_size, processing_samples))
    if preview_size > processing_samples:
        preview_windows = 1
    else:
        preview_windows = (
            int((processing_samples - preview_size) // config.preview_analysis_step) + 1
        )

    # Coarse memory estimates. One full stereo copy at the internal rate is the unit
    # of cost; the pre-resample stereo buffer can be larger when downsampling, so the
    # peak is taken over both.
    estimated_input_bytes = input_samples * effective_channels * BYTES_PER_SAMPLE
    estimated_processing_bytes = (
        processing_samples * effective_channels * BYTES_PER_SAMPLE
    )
    estimated_peak_bytes = int(
        round(
            max(estimated_input_bytes, estimated_processing_bytes) * PEAK_BUFFER_FACTOR
        )
    )

    return ResourceEstimate(
        duration_seconds=duration_seconds,
        sample_rate=sample_rate,
        channels=channels,
        internal_sample_rate=internal_sample_rate,
        effective_channels=effective_channels,
        channels_supported=channels_supported,
        input_samples=input_samples,
        processing_samples=processing_samples,
        exceeds_max_length=exceeds_max_length,
        below_min_length=below_min_length,
        divisions=divisions,
        piece_size=piece_size,
        preview_samples=preview_samples,
        preview_windows=preview_windows,
        estimated_input_bytes=estimated_input_bytes,
        estimated_processing_bytes=estimated_processing_bytes,
        estimated_peak_bytes=estimated_peak_bytes,
    )
