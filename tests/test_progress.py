# -*- coding: utf-8 -*-

"""Lightweight tests for the Matchering progress callback system.

Run with:
    python3 -m pytest tests/test_progress.py -v
"""

import numpy as np
import pytest
from unittest.mock import patch, MagicMock

from matchering.progress import (
    ProgressReporter,
    ProgressCallback,
    STAGE_PERCENTS,
    STAGE_PERCENT_MAP,
)


# ---------------------------------------------------------------------------
# 1. ProgressReporter unit tests
# ---------------------------------------------------------------------------

class TestProgressReporter:
    """Unit tests for the ProgressReporter wrapper."""

    def test_disabled_when_no_callback(self):
        r = ProgressReporter()
        assert not r.enabled
        # Must not raise
        r.report("loading")
        r.report("completed")
        r.report("nonexistent_stage")

    def test_enabled_when_callback_given(self):
        r = ProgressReporter(lambda s, p: None)
        assert r.enabled

    def test_reports_correct_stage_and_percent(self):
        calls = []
        r = ProgressReporter(lambda stage, pct: calls.append((stage, pct)))

        for stage, expected_pct in STAGE_PERCENTS:
            r.report(stage)

        assert calls == list(STAGE_PERCENTS)

    def test_unknown_stage_silently_ignored(self):
        calls = []
        r = ProgressReporter(lambda stage, pct: calls.append((stage, pct)))
        r.report("unknown_future_stage")
        assert calls == []

    def test_monotonicity_enforced(self):
        """Even if stages are reported out of order, percent never decreases."""
        calls = []
        r = ProgressReporter(lambda stage, pct: calls.append((stage, pct)))

        # Report in reverse order
        r.report("completed")   # 100
        r.report("loading")     # 0   -> should be clamped to 100

        percents = [pct for _, pct in calls]
        assert percents == sorted(percents), "Percents must be non-decreasing"
        assert percents[1] >= percents[0]

    def test_callback_exception_does_not_propagate(self):
        def bad_callback(stage, pct):
            raise RuntimeError("UI crashed!")

        r = ProgressReporter(bad_callback)
        # Must not raise
        r.report("loading")
        r.report("matching_levels")

    def test_default_reporter_is_noop(self):
        """ProgressReporter() with no args should be entirely safe."""
        from matchering.progress import ProgressReporter as PR
        r = PR()
        # Calling all stages should be fine
        for stage, _ in STAGE_PERCENTS:
            r.report(stage)


# ---------------------------------------------------------------------------
# 2. STAGE_PERCENTS stability tests
# ---------------------------------------------------------------------------

class TestStagePercents:
    """Verify that stage names and percentages remain stable across versions."""

    EXPECTED_STAGES = [
        "loading",
        "matching_levels",
        "matching_frequencies",
        "correcting_levels",
        "finalizing",
        "exporting",
        "making_previews",
        "completed",
    ]

    def test_all_expected_stages_present(self):
        stage_names = [s for s, _ in STAGE_PERCENTS]
        assert stage_names == self.EXPECTED_STAGES

    def test_starts_at_zero(self):
        assert STAGE_PERCENTS[0][1] == 0

    def test_ends_at_hundred(self):
        assert STAGE_PERCENTS[-1][1] == 100

    def test_strictly_increasing(self):
        percents = [pct for _, pct in STAGE_PERCENTS]
        for i in range(1, len(percents)):
            assert percents[i] > percents[i - 1], (
                f"Stage {STAGE_PERCENTS[i][0]} percent {percents[i]} "
                f"must be > previous {percents[i - 1]}"
            )

    def test_map_consistent_with_tuple(self):
        for stage, pct in STAGE_PERCENTS:
            assert STAGE_PERCENT_MAP[stage] == pct


# ---------------------------------------------------------------------------
# 3. Integration: process() fires callback at the right points
# ---------------------------------------------------------------------------

def _make_dummy_array(seconds=5, sr=44100):
    """Create a minimal stereo float64 array."""
    return np.zeros((sr * seconds, 2), dtype=np.float64)


class TestProcessIntegration:
    """Test that process() reports progress through the full pipeline."""

    @patch("matchering.core.create_preview")
    @patch("matchering.core.save")
    @patch("matchering.core.main")
    @patch("matchering.core.check_equality")
    @patch("matchering.core.check")
    @patch("matchering.core.load")
    def test_callback_receives_full_sequence_without_previews(
        self, mock_load, mock_check, mock_eq, mock_main, mock_save, mock_preview
    ):
        from matchering.core import process
        from matchering import Result, Config

        arr = _make_dummy_array()
        mock_load.return_value = (arr.copy(), 44100)
        mock_check.side_effect = lambda a, sr, c, n: (a, sr)
        mock_main.return_value = (arr.copy(), arr.copy(), None)

        calls = []
        process(
            target="target.wav",
            reference="ref.wav",
            results=[Result("out.wav", "PCM_16")],
            on_progress=lambda stage, pct: calls.append((stage, pct)),
        )

        stages_called = [s for s, _ in calls]
        # core.py reports: loading, exporting, completed
        # stages.main is mocked here, so its internal stages are tested
        # separately in TestStagesMainProgress.
        expected = [
            "loading",
            "exporting",
            "completed",
        ]
        assert stages_called == expected

        # Percents must be monotonically increasing
        percents = [p for _, p in calls]
        assert percents == sorted(percents)
        assert percents[0] == 0
        assert percents[-1] == 100

        # Preview stage must NOT appear
        assert "making_previews" not in stages_called

    @patch("matchering.preview_creator.save")
    @patch("matchering.preview_creator.fade")
    @patch("matchering.preview_creator.batch_rms_2d")
    @patch("matchering.preview_creator.strided_app_2d")
    @patch("matchering.preview_creator.clip")
    @patch("matchering.core.save")
    @patch("matchering.core.main")
    @patch("matchering.core.check_equality")
    @patch("matchering.core.check")
    @patch("matchering.core.load")
    def test_callback_receives_preview_stage(
        self,
        mock_load, mock_check, mock_eq, mock_main, mock_core_save,
        mock_clip, mock_strided, mock_rms, mock_fade, mock_preview_save,
    ):
        """End-to-end: process() with preview emits making_previews stage."""
        from matchering.core import process
        from matchering import Result

        arr = _make_dummy_array(seconds=2)
        piece = arr[:44100].copy()

        mock_load.return_value = (arr.copy(), 44100)
        mock_check.side_effect = lambda a, sr, c, n: (a, sr)
        mock_main.return_value = (arr.copy(), None, None)

        # create_preview internals
        mock_clip.return_value = arr
        mock_strided.return_value = np.array([piece, piece])
        mock_rms.return_value = np.array([0.1, 0.5])
        mock_fade.return_value = piece

        calls = []
        process(
            target="target.wav",
            reference="ref.wav",
            results=[Result("out.wav", "PCM_16")],
            preview_target=Result("prev_tgt.wav", "PCM_16"),
            on_progress=lambda stage, pct: calls.append((stage, pct)),
        )

        stages_called = [s for s, _ in calls]
        assert stages_called == [
            "loading",
            "exporting",
            "making_previews",
            "completed",
        ]

        percents = [p for _, p in calls]
        assert percents == sorted(percents)
        assert percents[-1] == 100

    @patch("matchering.core.create_preview")
    @patch("matchering.core.save")
    @patch("matchering.core.main")
    @patch("matchering.core.check_equality")
    @patch("matchering.core.check")
    @patch("matchering.core.load")
    def test_no_callback_does_not_crash(
        self, mock_load, mock_check, mock_eq, mock_main, mock_save, mock_preview
    ):
        """process() without on_progress must behave identically."""
        from matchering.core import process
        from matchering import Result

        arr = _make_dummy_array()
        mock_load.return_value = (arr.copy(), 44100)
        mock_check.side_effect = lambda a, sr, c, n: (a, sr)
        mock_main.return_value = (arr.copy(), arr.copy(), None)

        # Should not raise
        process(
            target="target.wav",
            reference="ref.wav",
            results=[Result("out.wav", "PCM_16")],
        )


# ---------------------------------------------------------------------------
# 4. Integration: stages.main() reports its 4 internal stages
# ---------------------------------------------------------------------------

class TestStagesMainProgress:
    """Test that stages.main() reports the four DSP stages in order."""

    @patch("matchering.stages.__finalize")
    @patch("matchering.stages.__correct_levels")
    @patch("matchering.stages.__match_frequencies")
    @patch("matchering.stages.__match_levels")
    def test_reports_four_stages(
        self, mock_levels, mock_freqs, mock_correct, mock_finalize
    ):
        from matchering.stages import main
        from matchering import Config

        arr = _make_dummy_array()

        mock_levels.return_value = (
            arr.copy(),   # target_mid
            arr.copy(),   # target_side
            1.0,          # final_amplitude_coefficient
            arr.copy(),   # target_mid_loudest_pieces
            arr.copy(),   # target_side_loudest_pieces
            arr.copy(),   # reference_mid_loudest_pieces
            arr.copy(),   # reference_side_loudest_pieces
            4,            # target_divisions
            44100,        # target_piece_size
            0.5,          # reference_match_rms
        )
        mock_freqs.return_value = (arr.copy(), arr.copy())
        mock_correct.return_value = arr.copy()
        mock_finalize.return_value = (arr.copy(), arr.copy(), None)

        calls = []
        reporter = ProgressReporter(lambda s, p: calls.append((s, p)))

        main(
            arr.copy(),
            arr.copy(),
            Config(),
            reporter=reporter,
        )

        stages_called = [s for s, _ in calls]
        assert stages_called == [
            "matching_levels",
            "matching_frequencies",
            "correcting_levels",
            "finalizing",
        ]

        # Percents match expected values
        percents = [p for _, p in calls]
        assert percents == [15, 35, 55, 70]

    def test_no_reporter_default_is_safe(self):
        """stages.main() with default ProgressReporter() must not crash."""
        # We don't even call main() here since it needs real arrays;
        # just verify the default argument doesn't blow up at import time.
        from matchering.stages import main
        import inspect
        sig = inspect.signature(main)
        default = sig.parameters["reporter"].default
        assert isinstance(default, ProgressReporter)
        assert not default.enabled


# ---------------------------------------------------------------------------
# 5. Integration: create_preview() reports "making_previews"
# ---------------------------------------------------------------------------

class TestCreatePreviewProgress:
    """Test that create_preview() reports the making_previews stage."""

    @patch("matchering.preview_creator.save")
    @patch("matchering.preview_creator.fade")
    @patch("matchering.preview_creator.batch_rms_2d")
    @patch("matchering.preview_creator.strided_app_2d")
    @patch("matchering.preview_creator.clip")
    def test_reports_making_previews(
        self, mock_clip, mock_strided, mock_rms, mock_fade, mock_save
    ):
        from matchering.preview_creator import create_preview
        from matchering import Result, Config

        arr = _make_dummy_array(seconds=2)
        piece = arr[:44100].copy()

        mock_clip.return_value = arr
        mock_strided.return_value = np.array([piece, piece])
        mock_rms.return_value = np.array([0.1, 0.5])
        mock_fade.return_value = piece

        calls = []
        reporter = ProgressReporter(lambda s, p: calls.append((s, p)))

        create_preview(
            arr, arr, Config(),
            preview_target=Result("pt.wav", "PCM_16"),
            preview_result=Result("pr.wav", "PCM_16"),
            reporter=reporter,
        )

        stages_called = [s for s, _ in calls]
        assert "making_previews" in stages_called

        # Check the percent value
        preview_calls = [(s, p) for s, p in calls if s == "making_previews"]
        assert preview_calls == [("making_previews", 90)]


# ---------------------------------------------------------------------------
# 6. Public API surface
# ---------------------------------------------------------------------------

class TestPublicAPI:
    """Verify that the progress types are accessible from the package root."""

    def test_progress_callback_importable(self):
        from matchering import ProgressCallback
        assert ProgressCallback is not None

    def test_stage_percents_importable(self):
        from matchering import STAGE_PERCENTS
        assert len(STAGE_PERCENTS) >= 7

    def test_process_accepts_on_progress(self):
        """process() signature must include on_progress parameter."""
        from matchering import process
        import inspect
        sig = inspect.signature(process)
        assert "on_progress" in sig.parameters
        # Default must be None
        assert sig.parameters["on_progress"].default is None
