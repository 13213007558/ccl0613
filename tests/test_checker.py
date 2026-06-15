# -*- coding: utf-8 -*-

"""
Checker-level tests for Matchering's pluggable resampler backend.

Tests cover:
- Config.resampler validation (None default, callable, non-callable rejection)
- Default resampy backend used when resampler is None
- Custom resampler is invoked with correct arguments
- Custom resampler output is propagated (not discarded)
- Resampler is skipped when sample rates already match
- Log code consistency: target → WARNING_TARGET_IS_RESAMPLED (3003),
                      reference → INFO_REFERENCE_IS_RESAMPLED (2202)
- Both target and reference honour the same custom resampler
"""

import math
from unittest.mock import MagicMock

import numpy as np
import pytest

from matchering.defaults import Config
from matchering.checker import check, check_equality
from matchering.log import Code, ModuleError
from matchering.log.handlers import set_handlers


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_stereo_sine(
    duration_sec: float = 0.5,
    sample_rate: int = 48000,
    freq: float = 440.0,
) -> np.ndarray:
    """Generate a stereo sine wave at the given sample rate."""
    n_samples = int(duration_sec * sample_rate)
    t = np.linspace(0, duration_sec, n_samples, endpoint=False)
    mono = (0.5 * np.sin(2 * math.pi * freq * t)).astype(np.float64)
    return np.column_stack([mono, mono])


class _LogCapture:
    """Collect log messages emitted during ``check()``."""

    def __init__(self):
        self.warnings: list[str] = []
        self.infos: list[str] = []
        self.debugs: list[str] = []

    def install(self, show_codes: bool = True):
        """Install handlers via ``matchering.log`` API."""
        set_handlers(
            warning_handler=self.warnings.append,
            info_handler=self.infos.append,
            debug_handler=self.debugs.append,
            show_codes=show_codes,
        )

    def has_code(self, code: Code) -> bool:
        """Return True if the given numeric code appears in any captured log."""
        prefix = str(int(code))
        return any(
            prefix in msg
            for msg in self.warnings + self.infos
        )


# ---------------------------------------------------------------------------
# Config validation
# ---------------------------------------------------------------------------

class TestConfigResampler:
    def test_default_is_none(self):
        cfg = Config()
        assert cfg.resampler is None

    def test_accepts_callable(self):
        fn = lambda a, o, t, **kw: a  # noqa: E731
        cfg = Config(resampler=fn)
        assert cfg.resampler is fn

    def test_rejects_non_callable(self):
        with pytest.raises(AssertionError):
            Config(resampler="not a function")

    def test_rejects_non_callable_int(self):
        with pytest.raises(AssertionError):
            Config(resampler=42)


# ---------------------------------------------------------------------------
# Default resampler (resampy)
# ---------------------------------------------------------------------------

class TestDefaultResampler:
    """When ``config.resampler`` is None, resampy is used transparently."""

    def test_resamples_target_from_48k(self):
        cfg = Config(internal_sample_rate=44100)
        sr_in = 48000
        audio = _make_stereo_sine(duration_sec=0.5, sample_rate=sr_in)

        logs = _LogCapture()
        logs.install()

        out, out_sr = check(audio, sr_in, cfg, "target")

        assert out_sr == 44100
        expected_len = int(audio.shape[0] * 44100 / sr_in)
        # resampy output length is close to expected but allow small tolerance
        assert abs(out.shape[0] - expected_len) <= 2
        assert out.shape[1] == 2
        assert logs.has_code(Code.WARNING_TARGET_IS_RESAMPLED)

    def test_resamples_reference_from_48k(self):
        cfg = Config(internal_sample_rate=44100)
        sr_in = 48000
        audio = _make_stereo_sine(duration_sec=0.5, sample_rate=sr_in)

        logs = _LogCapture()
        logs.install()

        out, out_sr = check(audio, sr_in, cfg, "reference")

        assert out_sr == 44100
        assert logs.has_code(Code.INFO_REFERENCE_IS_RESAMPLED)
        # Reference resample is INFO, not WARNING
        assert not logs.has_code(Code.WARNING_TARGET_IS_RESAMPLED)


# ---------------------------------------------------------------------------
# Custom resampler
# ---------------------------------------------------------------------------

class TestCustomResampler:
    """When ``config.resampler`` is set, the user callable is used."""

    def test_custom_resampler_is_called(self):
        mock_resampler = MagicMock(
            side_effect=lambda arr, o, t, **kw: arr  # passthrough
        )
        cfg = Config(internal_sample_rate=44100, resampler=mock_resampler)
        sr_in = 48000
        audio = _make_stereo_sine(duration_sec=0.5, sample_rate=sr_in)

        logs = _LogCapture()
        logs.install()

        check(audio, sr_in, cfg, "target")

        mock_resampler.assert_called_once()
        call_args = mock_resampler.call_args
        # Positional: (array, orig_sr, target_sr)
        assert call_args.args[0] is audio or np.array_equal(call_args.args[0], audio)
        assert call_args.args[1] == sr_in
        assert call_args.args[2] == 44100
        # axis keyword
        assert call_args.kwargs.get("axis", call_args[1].get("axis")) == 0
        assert logs.has_code(Code.WARNING_TARGET_IS_RESAMPLED)

    def test_custom_resampler_output_is_used(self):
        """The array returned by the custom resampler is what check() returns."""
        fake_output = np.ones((22050, 2), dtype=np.float64) * 0.42

        def my_resampler(arr, orig_sr, target_sr, **kw):
            return fake_output

        cfg = Config(internal_sample_rate=44100, resampler=my_resampler)
        sr_in = 48000
        audio = _make_stereo_sine(duration_sec=0.5, sample_rate=sr_in)

        out, out_sr = check(audio, sr_in, cfg, "target")

        assert out_sr == 44100
        np.testing.assert_array_equal(out, fake_output)

    def test_custom_resampler_used_for_reference(self):
        mock_resampler = MagicMock(
            side_effect=lambda arr, o, t, **kw: arr
        )
        cfg = Config(internal_sample_rate=44100, resampler=mock_resampler)
        sr_in = 48000
        audio = _make_stereo_sine(duration_sec=0.5, sample_rate=sr_in)

        logs = _LogCapture()
        logs.install()

        check(audio, sr_in, cfg, "reference")

        mock_resampler.assert_called_once()
        assert logs.has_code(Code.INFO_REFERENCE_IS_RESAMPLED)

    def test_custom_resampler_both_target_and_reference(self):
        """The same resampler is used for both target and reference."""
        call_log: list[str] = []

        def recording_resampler(arr, orig_sr, target_sr, **kw):
            call_log.append(f"{orig_sr}->{target_sr}")
            return arr  # passthrough

        cfg = Config(internal_sample_rate=44100, resampler=recording_resampler)
        sr_in = 48000
        audio = _make_stereo_sine(duration_sec=0.5, sample_rate=sr_in)

        check(audio, sr_in, cfg, "target")
        check(audio, sr_in, cfg, "reference")

        assert call_log == ["48000->44100", "48000->44100"]


# ---------------------------------------------------------------------------
# No-resample path
# ---------------------------------------------------------------------------

class TestNoResample:
    """When sample_rate == internal_sample_rate, the resampler is not called."""

    def test_resampler_not_called_when_sr_matches_target(self):
        mock_resampler = MagicMock()
        cfg = Config(internal_sample_rate=44100, resampler=mock_resampler)
        audio = _make_stereo_sine(duration_sec=0.5, sample_rate=44100)

        logs = _LogCapture()
        logs.install()

        out, out_sr = check(audio, 44100, cfg, "target")

        mock_resampler.assert_not_called()
        assert out_sr == 44100
        np.testing.assert_array_equal(out, audio)
        assert not logs.has_code(Code.WARNING_TARGET_IS_RESAMPLED)

    def test_resampler_not_called_when_sr_matches_reference(self):
        mock_resampler = MagicMock()
        cfg = Config(internal_sample_rate=44100, resampler=mock_resampler)
        audio = _make_stereo_sine(duration_sec=0.5, sample_rate=44100)

        logs = _LogCapture()
        logs.install()

        out, out_sr = check(audio, 44100, cfg, "reference")

        mock_resampler.assert_not_called()
        assert not logs.has_code(Code.INFO_REFERENCE_IS_RESAMPLED)


# ---------------------------------------------------------------------------
# Log code consistency
# ---------------------------------------------------------------------------

class TestLogCodeConsistency:
    """Target and reference must use their respective log codes."""

    def test_target_resample_logs_warning_3003(self):
        """Target resample must emit WARNING_TARGET_IS_RESAMPLED (3003)."""
        cfg = Config(internal_sample_rate=44100)
        audio = _make_stereo_sine(duration_sec=0.5, sample_rate=48000)

        logs = _LogCapture()
        logs.install()

        check(audio, 48000, cfg, "target")

        # Must have the target-specific warning
        assert logs.has_code(Code.WARNING_TARGET_IS_RESAMPLED)
        # Must NOT have the reference-specific info
        assert not logs.has_code(Code.INFO_REFERENCE_IS_RESAMPLED)

    def test_reference_resample_logs_info_2202(self):
        """Reference resample must emit INFO_REFERENCE_IS_RESAMPLED (2202)."""
        cfg = Config(internal_sample_rate=44100)
        audio = _make_stereo_sine(duration_sec=0.5, sample_rate=48000)

        logs = _LogCapture()
        logs.install()

        check(audio, 48000, cfg, "reference")

        # Must have the reference-specific info
        assert logs.has_code(Code.INFO_REFERENCE_IS_RESAMPLED)
        # Must NOT have the target-specific warning
        assert not logs.has_code(Code.WARNING_TARGET_IS_RESAMPLED)

    def test_custom_resampler_preserves_log_codes_target(self):
        """Even with a custom resampler, the correct log code is emitted."""
        cfg = Config(
            internal_sample_rate=44100,
            resampler=lambda arr, o, t, **kw: arr,
        )
        audio = _make_stereo_sine(duration_sec=0.5, sample_rate=48000)

        logs = _LogCapture()
        logs.install()

        check(audio, 48000, cfg, "target")
        assert logs.has_code(Code.WARNING_TARGET_IS_RESAMPLED)

    def test_custom_resampler_preserves_log_codes_reference(self):
        """Even with a custom resampler, the correct log code is emitted."""
        cfg = Config(
            internal_sample_rate=44100,
            resampler=lambda arr, o, t, **kw: arr,
        )
        audio = _make_stereo_sine(duration_sec=0.5, sample_rate=48000)

        logs = _LogCapture()
        logs.install()

        check(audio, 48000, cfg, "reference")
        assert logs.has_code(Code.INFO_REFERENCE_IS_RESAMPLED)


# ---------------------------------------------------------------------------
# check_equality (unchanged, but included for completeness)
# ---------------------------------------------------------------------------

class TestCheckEquality:
    def test_equal_arrays_raise(self):
        audio = _make_stereo_sine(duration_sec=0.2, sample_rate=44100)
        with pytest.raises(ModuleError):
            check_equality(audio, audio.copy())

    def test_different_arrays_pass(self):
        a = _make_stereo_sine(duration_sec=0.2, sample_rate=44100, freq=440)
        b = _make_stereo_sine(duration_sec=0.2, sample_rate=44100, freq=880)
        check_equality(a, b)  # should not raise
