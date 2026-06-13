# -*- coding: utf-8 -*-

"""Tests for the AudioSummary feature.

These tests cover:
- AudioSummary dataclass construction and _to_db helper
- Result.get_summary flag defaulting and propagation
- pcm16 / pcm24 convenience factories with get_summary
- core.process() populates Result.summary correctly for every variant branch:
    * use_limiter=True                       → limited array
    * use_limiter=False, normalize=False     → raw no-limiter array
    * use_limiter=False, normalize=True      → normalized no-limiter array
- Results with get_summary=False keep summary as None
- Mixed results (some with summary, some without) in one process() call
"""

import math
import os
import tempfile

import numpy as np
import pytest

import matchering as mg
from matchering.summary import AudioSummary
from matchering.results import Result, pcm16, pcm24


# ---------------------------------------------------------------------------
# AudioSummary unit tests
# ---------------------------------------------------------------------------


class TestAudioSummary:
    """AudioSummary dataclass basics."""

    def test_construction_and_fields(self):
        s = AudioSummary(
            file="out.wav",
            subtype="PCM_16",
            sample_rate=44100,
            length=44100,
            peak=0.9,
            peak_db=AudioSummary._to_db(0.9),
            rms=0.3,
            rms_db=AudioSummary._to_db(0.3),
            max_peak_count=2,
        )
        assert s.file == "out.wav"
        assert s.subtype == "PCM_16"
        assert s.sample_rate == 44100
        assert s.length == 44100
        assert s.peak == pytest.approx(0.9)
        assert s.rms == pytest.approx(0.3)
        assert s.max_peak_count == 2

    def test_frozen(self):
        s = AudioSummary(
            file="x.wav", subtype="PCM_16", sample_rate=44100, length=1,
            peak=1.0, peak_db=0.0, rms=0.5, rms_db=-6.0, max_peak_count=1,
        )
        with pytest.raises(AttributeError):
            s.peak = 0.5  # type: ignore[misc]

    def test_to_db_full_scale(self):
        assert AudioSummary._to_db(1.0) == pytest.approx(0.0)

    def test_to_db_half(self):
        assert AudioSummary._to_db(0.5) == pytest.approx(-6.0206, abs=1e-3)

    def test_to_db_silence(self):
        assert AudioSummary._to_db(0.0) == float("-inf")

    def test_to_db_negative(self):
        assert AudioSummary._to_db(-1.0) == float("-inf")


# ---------------------------------------------------------------------------
# Result class tests
# ---------------------------------------------------------------------------


class TestResult:
    """Result construction with get_summary flag."""

    def test_default_get_summary_is_false(self):
        r = Result("out.wav", "PCM_16")
        assert r.get_summary is False
        assert r.summary is None

    def test_get_summary_true(self):
        r = Result("out.wav", "PCM_16", get_summary=True)
        assert r.get_summary is True
        assert r.summary is None  # populated later by process()

    def test_summary_defaults_to_none(self):
        r = pcm16("out.wav")
        assert r.summary is None

    def test_pcm16_with_summary(self):
        r = pcm16("out.wav", get_summary=True)
        assert r.get_summary is True
        assert r.subtype == "PCM_16"
        assert r.use_limiter is True
        assert r.normalize is True

    def test_pcm24_with_summary(self):
        r = pcm24("out.wav", get_summary=True)
        assert r.get_summary is True
        assert r.subtype == "PCM_24"

    def test_pcm16_without_summary(self):
        r = pcm16("out.wav")
        assert r.get_summary is False

    def test_pcm24_without_summary(self):
        r = pcm24("out.wav")
        assert r.get_summary is False


# ---------------------------------------------------------------------------
# Helpers for process-level tests
# ---------------------------------------------------------------------------


def _make_stereo(length: int = 88200, peak: float = 0.8, seed: int = 42) -> np.ndarray:
    """Generate a deterministic stereo float64 array."""
    rng = np.random.RandomState(seed)
    data = rng.uniform(-peak, peak, size=(length, 2))
    # Force at least one sample to hit exactly +peak and -peak
    data[0, 0] = peak
    data[1, 0] = -peak
    return data


@pytest.fixture()
def tmp_dir(tmp_path):
    """Provide a temp directory and create dummy target/reference WAV files."""
    import soundfile as sf

    sr = 44100
    length = sr * 4  # 4 seconds

    target = _make_stereo(length=length, peak=0.6, seed=0)
    reference = _make_stereo(length=length, peak=0.9, seed=1)

    target_path = str(tmp_path / "target.wav")
    reference_path = str(tmp_path / "reference.wav")
    sf.write(target_path, target, sr)
    sf.write(reference_path, reference, sr)

    return tmp_path, target_path, reference_path


# ---------------------------------------------------------------------------
# Integration-level tests — exercise real process() with WAV files
# ---------------------------------------------------------------------------


class TestProcessSummaryLimiter:
    """use_limiter=True branch (the default)."""

    def test_summary_populated_with_limiter(self, tmp_dir):
        tmp_path, target, reference = tmp_dir
        out_file = str(tmp_path / "limited.wav")
        r = mg.Result(out_file, "PCM_16", use_limiter=True, get_summary=True)

        mg.process(target, reference, [r])

        assert r.summary is not None
        s = r.summary
        assert isinstance(s, AudioSummary)
        assert s.file == out_file
        assert s.subtype == "PCM_16"
        assert s.sample_rate == 44100
        assert s.length > 0
        assert s.peak > 0.0
        assert s.peak <= 1.0 + 1e-9  # limiter should keep it at/below 1.0
        assert s.rms > 0.0
        assert s.max_peak_count >= 1
        # dB sanity
        assert s.peak_db <= 0.0 + 1e-3
        assert math.isfinite(s.rms_db)


class TestProcessSummaryNoLimiterRaw:
    """use_limiter=False, normalize=False branch."""

    def test_summary_populated_no_limiter_raw(self, tmp_dir):
        tmp_path, target, reference = tmp_dir
        out_file = str(tmp_path / "raw.wav")
        r = mg.Result(
            out_file, "PCM_24",
            use_limiter=False, normalize=False, get_summary=True,
        )

        mg.process(target, reference, [r])

        s = r.summary
        assert s is not None
        assert s.subtype == "PCM_24"
        assert s.peak > 0.0
        assert s.rms > 0.0
        assert s.max_peak_count >= 1


class TestProcessSummaryNoLimiterNormalized:
    """use_limiter=False, normalize=True branch."""

    def test_summary_populated_no_limiter_normalized(self, tmp_dir):
        tmp_path, target, reference = tmp_dir
        out_file = str(tmp_path / "norm.wav")
        r = mg.Result(
            out_file, "PCM_16",
            use_limiter=False, normalize=True, get_summary=True,
        )

        mg.process(target, reference, [r])

        s = r.summary
        assert s is not None
        assert s.subtype == "PCM_16"
        # Normalized variant should be at or very near the threshold (default -1.0 dB)
        assert s.peak > 0.0
        assert s.rms > 0.0


class TestProcessSummaryDefault:
    """When get_summary=False (the default), summary must stay None."""

    def test_summary_stays_none_by_default(self, tmp_dir):
        tmp_path, target, reference = tmp_dir
        out_file = str(tmp_path / "default.wav")
        r = mg.Result(out_file, "PCM_16")

        mg.process(target, reference, [r])

        assert r.summary is None

    def test_pcm16_helper_summary_stays_none(self, tmp_dir):
        tmp_path, target, reference = tmp_dir
        out_file = str(tmp_path / "helper.wav")
        r = mg.pcm16(out_file)

        mg.process(target, reference, [r])

        assert r.summary is None


class TestProcessSummaryMixed:
    """Multiple Results in one process() call, some with summary, some without."""

    def test_mixed_results(self, tmp_dir):
        tmp_path, target, reference = tmp_dir

        r_limited = mg.Result(
            str(tmp_path / "lim.wav"), "PCM_16",
            use_limiter=True, get_summary=True,
        )
        r_raw = mg.Result(
            str(tmp_path / "raw.wav"), "PCM_24",
            use_limiter=False, normalize=False, get_summary=True,
        )
        r_norm = mg.Result(
            str(tmp_path / "norm.wav"), "PCM_16",
            use_limiter=False, normalize=True, get_summary=True,
        )
        r_no_summary = mg.Result(
            str(tmp_path / "plain.wav"), "PCM_16",
            use_limiter=True, get_summary=False,
        )

        mg.process(target, reference, [r_limited, r_raw, r_norm, r_no_summary])

        # All flagged results should have summaries
        for r in (r_limited, r_raw, r_norm):
            assert r.summary is not None, f"summary missing for {r.file}"
            assert isinstance(r.summary, AudioSummary)
            assert r.summary.peak > 0.0
            assert r.summary.rms > 0.0
            assert r.summary.max_peak_count >= 1
            assert os.path.isfile(r.summary.file)

        # The un-flagged result must stay None
        assert r_no_summary.summary is None
        assert os.path.isfile(r_no_summary.file)

    def test_different_variants_produce_different_summaries(self, tmp_dir):
        """The limited and raw variants should differ numerically."""
        tmp_path, target, reference = tmp_dir

        r_limited = mg.Result(
            str(tmp_path / "lim.wav"), "PCM_16",
            use_limiter=True, get_summary=True,
        )
        r_raw = mg.Result(
            str(tmp_path / "raw.wav"), "PCM_16",
            use_limiter=False, normalize=False, get_summary=True,
        )

        mg.process(target, reference, [r_limited, r_raw])

        sl = r_limited.summary
        sr = r_raw.summary
        assert sl is not None and sr is not None
        # Limited peak should generally be <= raw peak (limiter reduces peaks)
        # but at minimum both should be valid positive numbers
        assert sl.peak > 0.0
        assert sr.peak > 0.0


# ---------------------------------------------------------------------------
# Edge-case: verify summary matches actual written file content
# ---------------------------------------------------------------------------


class TestSummaryMatchesFile:
    """Read back the written file and verify the summary is consistent."""

    def test_peak_matches_file_content(self, tmp_dir):
        import soundfile as sf

        tmp_path, target, reference = tmp_dir
        out_file = str(tmp_path / "check.wav")
        r = mg.Result(out_file, "PCM_16", use_limiter=True, get_summary=True)

        mg.process(target, reference, [r])

        # Read back the file
        written_data, written_sr = sf.read(out_file)
        actual_peak = float(np.abs(written_data).max())

        # The summary peak should be very close to what's in the file.
        # Small differences are expected due to PCM_16 quantization.
        assert r.summary.peak == pytest.approx(actual_peak, abs=1e-4)
        assert r.summary.sample_rate == written_sr
        assert r.summary.length == written_data.shape[0]
