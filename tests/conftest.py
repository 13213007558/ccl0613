# -*- coding: utf-8 -*-
"""Shared fixtures for Matchering tests."""

import os
import numpy as np
import soundfile as sf
import pytest

import matchering as mg
from matchering import Config


SR = 44100
DURATION = 3  # seconds
N_SAMPLES = SR * DURATION


def _make_stereo_tone(freq_l=440.0, freq_r=550.0, n=N_SAMPLES, sr=SR, amplitude=0.3):
    """Generate a stereo sine-wave signal."""
    t = np.arange(n) / sr
    left = amplitude * np.sin(2 * np.pi * freq_l * t)
    right = amplitude * np.sin(2 * np.pi * freq_r * t)
    return np.column_stack([left, right])


@pytest.fixture()
def small_config():
    """A Config with reduced parameters suitable for short test signals."""
    return Config(
        internal_sample_rate=SR,
        fft_size=512,
        max_piece_size=1,
        max_length=30,
        rms_correction_steps=1,
        preview_size=6,
        preview_analysis_step=2,
        preview_fade_size=0.5,
    )


@pytest.fixture()
def wav_dir(tmp_path, small_config):
    """Write synthetic target/reference WAV files and return their paths."""
    target = _make_stereo_tone(440, 550, amplitude=0.25)
    # Reference has a different spectral balance so that matching is non-trivial
    reference = (
        0.2 * _make_stereo_tone(880, 1100, amplitude=0.35)
        + 0.1 * _make_stereo_tone(220, 330, amplitude=0.2)
    )

    target_path = str(tmp_path / "target.wav")
    reference_path = str(tmp_path / "reference.wav")
    result_path = str(tmp_path / "result.wav")

    sf.write(target_path, target, SR)
    sf.write(reference_path, reference, SR)

    return target_path, reference_path, result_path
