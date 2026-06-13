# -*- coding: utf-8 -*-

import pytest
import numpy as np
from matchering.defaults import Config


@pytest.fixture
def config():
    return Config()


@pytest.fixture
def stereo_sine_44100():
    """1-second stereo sine wave at 44100 Hz, amplitude 0.5."""
    sr = 44100
    t = np.linspace(0, 1, sr, endpoint=False)
    mono = (0.5 * np.sin(2 * np.pi * 440 * t)).reshape(-1, 1)
    return np.repeat(mono, 2, axis=1), sr


@pytest.fixture
def mono_sine_44100():
    """1-second mono sine wave at 44100 Hz."""
    sr = 44100
    t = np.linspace(0, 1, sr, endpoint=False)
    return (0.5 * np.sin(2 * np.pi * 440 * t)).reshape(-1, 1), sr


@pytest.fixture
def clipped_stereo():
    """Stereo signal with hard clipping at +/-1.0."""
    sr = 44100
    t = np.linspace(0, 1, sr, endpoint=False)
    sig = np.clip(2.0 * np.sin(2 * np.pi * 440 * t), -1.0, 1.0).reshape(-1, 1)
    return np.repeat(sig, 2, axis=1), sr


@pytest.fixture
def short_stereo():
    """Stereo signal that is too short (100 samples at 44100)."""
    sr = 44100
    return np.zeros((100, 2), dtype=np.float64), sr


@pytest.fixture
def three_channel():
    """3-channel audio (unsupported)."""
    sr = 44100
    return np.zeros((44100, 3), dtype=np.float64), sr
