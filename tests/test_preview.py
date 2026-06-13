# -*- coding: utf-8 -*-

"""Tests for preview snippet selection (loudest auto + explicit preview_start)."""

import os
import sys
import tempfile

import numpy as np
import pytest
import soundfile as sf

# Ensure the local package is importable when running from the repo root
sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from matchering.defaults import Config
from matchering.preview_creator import create_preview
from matchering.results import Result

# ---------------------------------------------------------------------------
# Constants — chosen so the audio stays tiny while satisfying all Config
# assertions (preview_size > 5 s, preview_analysis_step > 1 s, etc.)
# ---------------------------------------------------------------------------
SR = 1000          # internal sample rate (Hz)
AUDIO_SEC = 20     # total audio duration (seconds)
PREVIEW_SEC = 6    # preview window (seconds)
STEP_SEC = 2       # analysis step (seconds)
FFT_SIZE = 64      # keep small; audio length must exceed this


def _stereo(length: int, amplitude: float) -> np.ndarray:
    """Return a constant-amplitude stereo signal of *length* samples."""
    return np.full((length, 2), amplitude, dtype=np.float64)


def _make_config(preview_start=None) -> Config:
    """Build a Config tuned for fast small-array tests."""
    return Config(
        internal_sample_rate=SR,
        fft_size=FFT_SIZE,
        max_length=AUDIO_SEC + 1,
        max_piece_size=PREVIEW_SEC + 1,
        preview_size=PREVIEW_SEC,
        preview_analysis_step=STEP_SEC,
        preview_fade_size=0.1,       # 100 samples — tiny fade for small arrays
        preview_fade_coefficient=8,
        preview_start=preview_start,
    )


def _make_audio() -> np.ndarray:
    """20 s stereo signal: 0–6 s quiet, 6–12 s loud, 12–20 s medium."""
    quiet  = _stereo(6000, 0.05)   # 0 – 6 s
    loud   = _stereo(6000, 0.80)   # 6 – 12 s
    medium = _stereo(8000, 0.30)   # 12 – 20 s
    return np.concatenate([quiet, loud, medium], axis=0)


def _tmp_result(suffix: str = ".wav") -> Result:
    fd, path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    return Result(file=path, subtype="PCM_16", use_limiter=True, normalize=False)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestDefaultLoudest:
    """Without preview_start the loudest segment must be chosen."""

    def test_picks_loud_region(self):
        cfg = _make_config()
        target = _make_audio()
        result = _make_audio() * 0.9          # result is slightly quieter

        rt = _tmp_result()
        rr = _tmp_result()
        try:
            create_preview(target, result, cfg, rt, rr)
            data = sf.read(rt.file)[0]                   # read back saved WAV
        finally:
            os.unlink(rt.file)
            os.unlink(rr.file)

        # The saved preview must contain mostly the LOUD region (amplitude ~0.8*0.9).
        # Its max absolute value should clearly exceed 0.4.
        assert np.abs(data).max() > 0.4, (
            f"Expected loudest segment (max > 0.4), got max={np.abs(data).max():.4f}"
        )

    def test_preview_length_equals_preview_size(self):
        cfg = _make_config()
        target = _make_audio()
        result = _make_audio()

        rt = _tmp_result()
        rr = _tmp_result()
        try:
            create_preview(target, result, cfg, rt, rr)
            data = sf.read(rt.file)[0]
        finally:
            os.unlink(rt.file)
            os.unlink(rr.file)

        # Fade is applied (subset), so length stays at preview_size samples
        # (fades modify values in-place, not length).
        assert data.shape[0] == PREVIEW_SEC * SR

    def test_target_and_result_are_same_segment(self):
        """Target and result previews must come from the same time window."""
        cfg = _make_config()
        target = _make_audio()
        result = _make_audio() * 0.5   # different amplitude → distinguishable

        rt = _tmp_result()
        rr = _tmp_result()
        try:
            create_preview(target, result, cfg, rt, rr)
            t_data = sf.read(rt.file)[0]
            r_data = sf.read(rr.file)[0]
        finally:
            os.unlink(rt.file)
            os.unlink(rr.file)

        # Both were extracted from the same index, so their non-zero regions
        # (after fade) must align.  The ratio r/t should be ≈ 0.5 everywhere
        # the signal is non-negligible.
        mask = np.abs(t_data) > 0.01
        ratio = r_data[mask] / t_data[mask]
        assert np.allclose(ratio, 0.5, atol=0.05), (
            f"Target and result previews are not from the same segment "
            f"(mean ratio {ratio.mean():.4f}, expected 0.5)"
        )


class TestExplicitStart:
    """With preview_start set, that exact offset must be used."""

    def test_exact_offset_extraction(self):
        start_sec = 13.0
        cfg = _make_config(preview_start=start_sec)
        target = _make_audio()
        result = _make_audio()

        rt = _tmp_result()
        rr = _tmp_result()
        try:
            create_preview(target, result, cfg, rt, rr)
            data = sf.read(rt.file)[0]
        finally:
            os.unlink(rt.file)
            os.unlink(rr.file)

        # At t=13 s the signal is medium (amplitude 0.30), so max ≈ 0.30
        # (minus a tiny fade at the edges).
        assert 0.15 < np.abs(data).max() < 0.35, (
            f"Expected medium region (0.15 < max < 0.35), "
            f"got max={np.abs(data).max():.4f}"
        )

    def test_length_is_preview_size(self):
        cfg = _make_config(preview_start=0.0)
        target = _make_audio()
        result = _make_audio()

        rt = _tmp_result()
        rr = _tmp_result()
        try:
            create_preview(target, result, cfg, rt, rr)
            data = sf.read(rt.file)[0]
        finally:
            os.unlink(rt.file)
            os.unlink(rr.file)

        assert data.shape[0] == PREVIEW_SEC * SR

    def test_target_and_result_same_segment_explicit(self):
        cfg = _make_config(preview_start=2.0)
        target = _make_audio()
        result = _make_audio() * 0.5

        rt = _tmp_result()
        rr = _tmp_result()
        try:
            create_preview(target, result, cfg, rt, rr)
            t_data = sf.read(rt.file)[0]
            r_data = sf.read(rr.file)[0]
        finally:
            os.unlink(rt.file)
            os.unlink(rr.file)

        mask = np.abs(t_data) > 0.01
        ratio = r_data[mask] / t_data[mask]
        assert np.allclose(ratio, 0.5, atol=0.05)


class TestExplicitStartValidation:
    """Config and runtime validation for preview_start."""

    def test_config_rejects_negative_start(self):
        with pytest.raises(AssertionError):
            _make_config(preview_start=-1.0)

    def test_raises_when_start_exceeds_audio(self):
        cfg = _make_config(preview_start=18.0)   # 18 s + 6 s = 24 s > 20 s
        target = _make_audio()
        result = _make_audio()

        rt = _tmp_result()
        rr = _tmp_result()
        try:
            with pytest.raises(ValueError, match="exceeds audio length"):
                create_preview(target, result, cfg, rt, rr)
        finally:
            os.unlink(rt.file)
            os.unlink(rr.file)

    def test_zero_start_is_valid(self):
        """preview_start=0 means 'from the very beginning'."""
        cfg = _make_config(preview_start=0.0)
        target = _make_audio()
        result = _make_audio()

        rt = _tmp_result()
        rr = _tmp_result()
        try:
            create_preview(target, result, cfg, rt, rr)
            data = sf.read(rt.file)[0]
        finally:
            os.unlink(rt.file)
            os.unlink(rr.file)

        # From t=0 s the signal is quiet (amplitude 0.05).
        assert np.abs(data).max() < 0.1


class TestPreviewOnlyTargetOrResult:
    """Either preview_target or preview_result may be None."""

    def test_only_target(self):
        cfg = _make_config(preview_start=1.0)
        target = _make_audio()
        result = _make_audio()

        rt = _tmp_result()
        try:
            create_preview(target, result, cfg, rt, None)
            assert os.path.exists(rt.file)
        finally:
            os.unlink(rt.file)

    def test_only_result(self):
        cfg = _make_config()
        target = _make_audio()
        result = _make_audio()

        rr = _tmp_result()
        try:
            create_preview(target, result, cfg, None, rr)
            assert os.path.exists(rr.file)
        finally:
            os.unlink(rr.file)
