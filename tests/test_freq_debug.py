# -*- coding: utf-8 -*-
"""Tests for the optional frequency-response debug export feature."""

import numpy as np
import pytest

import matchering as mg
from matchering import Config, Result, pcm16
from matchering.stage_helpers.match_frequencies import get_fir
from matchering.freq_debug import load_freq_debug, plot_freq_debug


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SR = 44100
FFT_SIZE = 512
N_BINS = FFT_SIZE // 2 + 1  # expected number of frequency bins


def _random_loudest_pieces(n_pieces=4, piece_size=SR):
    """Return a 2-D array shaped like loudest-piece stacks."""
    rng = np.random.default_rng(42)
    return rng.standard_normal((n_pieces, piece_size))


# ---------------------------------------------------------------------------
# get_fir — return_debug flag
# ---------------------------------------------------------------------------


class TestGetFirDebug:
    """Unit tests for :func:`get_fir` with ``return_debug``."""

    def test_default_returns_ndarray(self, small_config):
        target = _random_loudest_pieces()
        reference = _random_loudest_pieces()
        fir = get_fir(target, reference, "mid", small_config)
        assert isinstance(fir, np.ndarray), "Default get_fir must return a plain ndarray"

    def test_debug_returns_tuple(self, small_config):
        target = _random_loudest_pieces()
        reference = _random_loudest_pieces()
        result = get_fir(target, reference, "mid", small_config, return_debug=True)
        assert isinstance(result, tuple) and len(result) == 2

    def test_debug_fir_unchanged(self, small_config):
        """The FIR computed with return_debug must be identical to the default."""
        target = _random_loudest_pieces()
        reference = _random_loudest_pieces()
        fir_default = get_fir(target, reference, "mid", small_config)
        fir_debug, _ = get_fir(target, reference, "mid", small_config, return_debug=True)
        np.testing.assert_array_equal(fir_default, fir_debug)

    # -- Array shape tests --------------------------------------------------

    def test_freq_axis_shape(self, small_config):
        _, info = get_fir(
            _random_loudest_pieces(),
            _random_loudest_pieces(),
            "mid",
            small_config,
            return_debug=True,
        )
        assert info["freq_axis"].shape == (N_BINS,)

    def test_target_avg_fft_shape(self, small_config):
        _, info = get_fir(
            _random_loudest_pieces(),
            _random_loudest_pieces(),
            "mid",
            small_config,
            return_debug=True,
        )
        assert info["target_avg_fft"].shape == (N_BINS,)

    def test_reference_avg_fft_shape(self, small_config):
        _, info = get_fir(
            _random_loudest_pieces(),
            _random_loudest_pieces(),
            "side",
            small_config,
            return_debug=True,
        )
        assert info["reference_avg_fft"].shape == (N_BINS,)

    def test_matching_curve_shape(self, small_config):
        _, info = get_fir(
            _random_loudest_pieces(),
            _random_loudest_pieces(),
            "mid",
            small_config,
            return_debug=True,
        )
        assert info["matching_curve"].shape == (N_BINS,)

    def test_all_debug_arrays_1d(self, small_config):
        _, info = get_fir(
            _random_loudest_pieces(),
            _random_loudest_pieces(),
            "side",
            small_config,
            return_debug=True,
        )
        for key, arr in info.items():
            assert arr.ndim == 1, f"{key} must be 1-D, got ndim={arr.ndim}"

    def test_fir_shape(self, small_config):
        fir, _ = get_fir(
            _random_loudest_pieces(),
            _random_loudest_pieces(),
            "mid",
            small_config,
            return_debug=True,
        )
        assert fir.shape == (FFT_SIZE,), f"FIR shape should be ({FFT_SIZE},), got {fir.shape}"

    def test_freq_axis_monotonic(self, small_config):
        _, info = get_fir(
            _random_loudest_pieces(),
            _random_loudest_pieces(),
            "mid",
            small_config,
            return_debug=True,
        )
        assert np.all(np.diff(info["freq_axis"]) >= 0), "freq_axis must be monotonically increasing"

    def test_spectra_non_negative(self, small_config):
        _, info = get_fir(
            _random_loudest_pieces(),
            _random_loudest_pieces(),
            "mid",
            small_config,
            return_debug=True,
        )
        assert np.all(info["target_avg_fft"] >= 0), "target_avg_fft must be non-negative"
        assert np.all(info["reference_avg_fft"] >= 0), "reference_avg_fft must be non-negative"

    def test_matching_curve_positive(self, small_config):
        _, info = get_fir(
            _random_loudest_pieces(),
            _random_loudest_pieces(),
            "mid",
            small_config,
            return_debug=True,
        )
        assert np.all(info["matching_curve"] >= 0), "matching_curve must be non-negative"


# ---------------------------------------------------------------------------
# stages.main — freq_debug flag
# ---------------------------------------------------------------------------


class TestStagesMainFreqDebug:
    """Integration tests for :func:`stages.main` with ``freq_debug``."""

    def test_default_returns_none_debug(self, small_config, wav_dir):
        from matchering import load, check
        from matchering.stages import main

        target_path, reference_path, _ = wav_dir
        target, sr = load(target_path, "target", "")
        target, sr = check(target, sr, small_config, "target")
        reference, sr = load(reference_path, "reference", "")
        reference, sr = check(reference, sr, small_config, "reference")

        *_, freq_debug_data = main(
            target, reference, small_config, freq_debug=False
        )
        assert freq_debug_data is None

    def test_freq_debug_returns_dict(self, small_config, wav_dir):
        from matchering import load, check
        from matchering.stages import main

        target_path, reference_path, _ = wav_dir
        target, sr = load(target_path, "target", "")
        target, sr = check(target, sr, small_config, "target")
        reference, sr = load(reference_path, "reference", "")
        reference, sr = check(reference, sr, small_config, "reference")

        *_, freq_debug_data = main(
            target, reference, small_config, freq_debug=True
        )
        assert isinstance(freq_debug_data, dict)
        assert "mid" in freq_debug_data
        assert "side" in freq_debug_data

    def test_debug_data_shapes(self, small_config, wav_dir):
        from matchering import load, check
        from matchering.stages import main

        target_path, reference_path, _ = wav_dir
        target, sr = load(target_path, "target", "")
        target, sr = check(target, sr, small_config, "target")
        reference, sr = load(reference_path, "reference", "")
        reference, sr = check(reference, sr, small_config, "reference")

        *_, freq_debug_data = main(
            target, reference, small_config, freq_debug=True
        )
        for channel in ("mid", "side"):
            ch = freq_debug_data[channel]
            assert ch["freq_axis"].shape == (N_BINS,), (
                f"{channel} freq_axis shape mismatch"
            )
            assert ch["target_avg_fft"].shape == (N_BINS,), (
                f"{channel} target_avg_fft shape mismatch"
            )
            assert ch["reference_avg_fft"].shape == (N_BINS,), (
                f"{channel} reference_avg_fft shape mismatch"
            )
            assert ch["matching_curve"].shape == (N_BINS,), (
                f"{channel} matching_curve shape mismatch"
            )


# ---------------------------------------------------------------------------
# core.process — debug_freq_export parameter
# ---------------------------------------------------------------------------


class TestProcessDebugFreqExport:
    """End-to-end tests for :func:`process` with ``debug_freq_export``."""

    def test_default_process_no_extra_file(self, small_config, wav_dir):
        """Without debug_freq_export, no .npz file should be created."""
        target_path, reference_path, result_path = wav_dir
        mg.process(
            target=target_path,
            reference=reference_path,
            results=[pcm16(result_path)],
            config=small_config,
        )
        # No .npz file should exist
        npz_path = result_path + ".npz"
        assert not __import__("os").path.exists(npz_path)

    def test_debug_export_creates_npz(self, small_config, wav_dir, tmp_path):
        target_path, reference_path, result_path = wav_dir
        npz_path = str(tmp_path / "freq_debug.npz")

        mg.process(
            target=target_path,
            reference=reference_path,
            results=[pcm16(result_path)],
            config=small_config,
            debug_freq_export=npz_path,
        )

        assert __import__("os").path.exists(npz_path), "NPZ file was not created"

    def test_npz_roundtrip_shapes(self, small_config, wav_dir, tmp_path):
        target_path, reference_path, result_path = wav_dir
        npz_path = str(tmp_path / "freq_debug.npz")

        mg.process(
            target=target_path,
            reference=reference_path,
            results=[pcm16(result_path)],
            config=small_config,
            debug_freq_export=npz_path,
        )

        data = load_freq_debug(npz_path)
        for channel in ("mid", "side"):
            assert data[channel]["freq_axis"].shape == (N_BINS,)
            assert data[channel]["target_avg_fft"].shape == (N_BINS,)
            assert data[channel]["reference_avg_fft"].shape == (N_BINS,)
            assert data[channel]["matching_curve"].shape == (N_BINS,)

    def test_npz_freq_axis_range(self, small_config, wav_dir, tmp_path):
        target_path, reference_path, result_path = wav_dir
        npz_path = str(tmp_path / "freq_debug.npz")

        mg.process(
            target=target_path,
            reference=reference_path,
            results=[pcm16(result_path)],
            config=small_config,
            debug_freq_export=npz_path,
        )

        data = load_freq_debug(npz_path)
        freq = data["mid"]["freq_axis"]
        assert freq[0] == pytest.approx(0.0)
        assert freq[-1] == pytest.approx(SR / 2)


# ---------------------------------------------------------------------------
# plot_freq_debug
# ---------------------------------------------------------------------------


class TestPlotFreqDebug:
    """Tests for the plotting helper."""

    @pytest.fixture()
    def debug_data(self):
        """Synthetic debug data matching real output structure."""
        freq_axis = np.linspace(0, SR / 2, N_BINS)
        rng = np.random.default_rng(0)
        make = lambda: np.abs(rng.standard_normal(N_BINS)) + 0.01
        return {
            "mid": {
                "freq_axis": freq_axis,
                "target_avg_fft": make(),
                "reference_avg_fft": make(),
                "matching_curve": make(),
            },
            "side": {
                "freq_axis": freq_axis,
                "target_avg_fft": make(),
                "reference_avg_fft": make(),
                "matching_curve": make(),
            },
        }

    def test_plot_returns_figure(self, debug_data):
        matplotlib = pytest.importorskip("matplotlib")
        fig = plot_freq_debug(debug_data)
        import matplotlib.figure

        assert isinstance(fig, matplotlib.figure.Figure)
        import matplotlib.pyplot as plt

        plt.close(fig)

    def test_plot_saves_to_file(self, debug_data, tmp_path):
        pytest.importorskip("matplotlib")
        out = str(tmp_path / "debug_plot.png")
        fig = plot_freq_debug(debug_data, output_path=out)
        assert __import__("os").path.exists(out)
        import matplotlib.pyplot as plt

        plt.close(fig)

    def test_plot_from_npz_path(self, small_config, wav_dir, tmp_path):
        pytest.importorskip("matplotlib")
        target_path, reference_path, result_path = wav_dir
        npz_path = str(tmp_path / "freq_debug.npz")

        mg.process(
            target=target_path,
            reference=reference_path,
            results=[pcm16(result_path)],
            config=small_config,
            debug_freq_export=npz_path,
        )

        fig = plot_freq_debug(npz_path)
        import matplotlib.figure

        assert isinstance(fig, matplotlib.figure.Figure)
        import matplotlib.pyplot as plt

        plt.close(fig)

    def test_plot_axes_count(self, debug_data):
        """Should produce exactly 4 subplots: 2 channels x 2 plot types."""
        pytest.importorskip("matplotlib")
        fig = plot_freq_debug(debug_data)
        assert len(fig.axes) == 4
        import matplotlib.pyplot as plt

        plt.close(fig)
