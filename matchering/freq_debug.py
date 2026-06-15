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


def load_freq_debug(path: str) -> dict:
    """Load frequency response debug data from an ``.npz`` file.

    Returns a dict with the structure::

        {
            "mid": {
                "freq_axis": np.ndarray,
                "target_avg_fft": np.ndarray,
                "reference_avg_fft": np.ndarray,
                "matching_curve": np.ndarray,
            },
            "side": { ... same keys ... },
        }
    """
    raw = np.load(path)
    result = {}
    for channel in ("mid", "side"):
        result[channel] = {
            "freq_axis": raw[f"{channel}_freq_axis"],
            "target_avg_fft": raw[f"{channel}_target_avg_fft"],
            "reference_avg_fft": raw[f"{channel}_reference_avg_fft"],
            "matching_curve": raw[f"{channel}_matching_curve"],
        }
    return result


def plot_freq_debug(path_or_data, output_path: str = None, show: bool = False):
    """Plot mid/side target & reference average spectra and matching curves.

    Parameters
    ----------
    path_or_data : str or dict
        Either a path to an ``.npz`` file produced by
        :func:`matchering.process` with ``debug_freq_export``, or the dict
        returned by :func:`load_freq_debug`.
    output_path : str, optional
        If given, save the figure to this path (e.g. ``"debug.png"``).
    show : bool
        If ``True``, call ``plt.show()`` after drawing.

    Returns
    -------
    matplotlib.figure.Figure
        The generated figure object.
    """
    try:
        import matplotlib

        if not show:
            matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        raise ImportError(
            "matplotlib is required for plot_freq_debug. "
            "Install it with: pip install matplotlib"
        )

    data = load_freq_debug(path_or_data) if isinstance(path_or_data, str) else path_or_data

    fig, axes = plt.subplots(2, 2, figsize=(14, 8))
    fig.suptitle("Matchering — Frequency Response Debug", fontsize=14)

    for col, channel in enumerate(("mid", "side")):
        ch = data[channel]
        freq = ch["freq_axis"]

        # --- Top row: average magnitude spectra (dB) ---
        ax_top = axes[0, col]
        mask = freq > 0
        f = freq[mask]

        def _to_db(arr):
            safe = np.maximum(arr[mask], 1e-10)
            return 20 * np.log10(safe)

        ax_top.plot(f, _to_db(ch["target_avg_fft"]), label="Target", alpha=0.8)
        ax_top.plot(f, _to_db(ch["reference_avg_fft"]), label="Reference", alpha=0.8)
        ax_top.set_title(f"{channel.capitalize()} — Average Spectrum")
        ax_top.set_xlabel("Frequency (Hz)")
        ax_top.set_ylabel("Magnitude (dB)")
        ax_top.set_xscale("log")
        ax_top.legend()
        ax_top.grid(True, alpha=0.3)

        # --- Bottom row: matching (EQ) curve (dB) ---
        ax_bot = axes[1, col]
        curve_db = 20 * np.log10(np.maximum(ch["matching_curve"][mask], 1e-10))
        ax_bot.plot(f, curve_db, color="tab:green", alpha=0.9)
        ax_bot.axhline(0, color="grey", linewidth=0.8, linestyle="--")
        ax_bot.set_title(f"{channel.capitalize()} — Matching Curve (EQ)")
        ax_bot.set_xlabel("Frequency (Hz)")
        ax_bot.set_ylabel("Gain (dB)")
        ax_bot.set_xscale("log")
        ax_bot.grid(True, alpha=0.3)

    fig.tight_layout(rect=[0, 0, 1, 0.95])

    if output_path:
        fig.savefig(output_path, dpi=150)

    if show:
        plt.show()

    return fig
