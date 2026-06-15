# -*- coding: utf-8 -*-

"""Tests for matchering.album — batch album mastering helper.

All tests mock ``matchering.album.process`` so that no real audio files are
needed.  The goal is to verify the *orchestration* logic: iteration, error
handling, callbacks, and result aggregation.
"""

import os
from unittest.mock import patch, MagicMock

import pytest

from matchering.album import (
    AlbumResult,
    TrackResult,
    process_album,
    _default_results_factory,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

TARGETS = [
    "/album/track01.wav",
    "/album/track02.wav",
    "/album/track03.wav",
]
REFERENCE = "/album/reference_master.wav"


def _noop_results_factory(target):
    """Return a single mock Result for any target."""
    mock_result = MagicMock()
    mock_result.file = target.replace(".wav", "_out.wav")
    mock_result.subtype = "PCM_16"
    mock_result.use_limiter = True
    mock_result.normalize = True
    return [mock_result]


# ---------------------------------------------------------------------------
# TrackResult tests
# ---------------------------------------------------------------------------


class TestTrackResult:
    def test_success_repr(self):
        tr = TrackResult(target="foo.wav", success=True)
        assert "OK" in repr(tr)
        assert "foo.wav" in repr(tr)

    def test_failure_repr(self):
        tr = TrackResult(target="bar.wav", success=False, error="boom")
        assert "FAIL" in repr(tr)
        assert "boom" in repr(tr)

    def test_defaults(self):
        tr = TrackResult(target="x.wav", success=True)
        assert tr.error is None


# ---------------------------------------------------------------------------
# AlbumResult tests
# ---------------------------------------------------------------------------


class TestAlbumResult:
    def test_empty(self):
        ar = AlbumResult()
        assert ar.total == 0
        assert ar.succeeded == 0
        assert ar.failed == 0
        # all_succeeded requires at least one track
        assert ar.all_succeeded is False

    def test_all_succeeded(self):
        ar = AlbumResult(
            tracks=[
                TrackResult("a.wav", True),
                TrackResult("b.wav", True),
            ]
        )
        assert ar.total == 2
        assert ar.succeeded == 2
        assert ar.failed == 0
        assert ar.all_succeeded is True

    def test_mixed(self):
        ar = AlbumResult(
            tracks=[
                TrackResult("a.wav", True),
                TrackResult("b.wav", False, error="oops"),
                TrackResult("c.wav", True),
            ]
        )
        assert ar.total == 3
        assert ar.succeeded == 2
        assert ar.failed == 1
        assert ar.all_succeeded is False

    def test_summary_contains_details(self):
        ar = AlbumResult(
            tracks=[
                TrackResult("ok.wav", True),
                TrackResult("bad.wav", False, error="disk full"),
            ]
        )
        s = ar.summary()
        assert "1/2 succeeded" in s
        assert "[+] ok.wav" in s
        assert "[x] bad.wav" in s
        assert "disk full" in s

    def test_repr(self):
        ar = AlbumResult(
            tracks=[TrackResult("a.wav", True), TrackResult("b.wav", False)]
        )
        r = repr(ar)
        assert "total=2" in r
        assert "succeeded=1" in r
        assert "failed=1" in r


# ---------------------------------------------------------------------------
# process_album tests — all succeed
# ---------------------------------------------------------------------------


class TestProcessAlbumAllSucceed:
    @patch("matchering.album.process")
    def test_all_tracks_processed(self, mock_process):
        result = process_album(
            targets=TARGETS,
            reference=REFERENCE,
            results_factory=_noop_results_factory,
        )
        assert mock_process.call_count == 3
        assert result.total == 3
        assert result.all_succeeded is True

    @patch("matchering.album.process")
    def test_reference_passed_to_every_call(self, mock_process):
        process_album(
            targets=TARGETS,
            reference=REFERENCE,
            results_factory=_noop_results_factory,
        )
        for call in mock_process.call_args_list:
            assert call.kwargs["reference"] == REFERENCE

    @patch("matchering.album.process")
    def test_each_target_passed(self, mock_process):
        process_album(
            targets=TARGETS,
            reference=REFERENCE,
            results_factory=_noop_results_factory,
        )
        called_targets = [c.kwargs["target"] for c in mock_process.call_args_list]
        assert called_targets == TARGETS

    @patch("matchering.album.process")
    def test_results_from_factory_passed(self, mock_process):
        expected_results = [MagicMock()]

        def factory(target):
            return expected_results

        process_album(
            targets=["/t.wav"],
            reference=REFERENCE,
            results_factory=factory,
        )
        assert mock_process.call_args.kwargs["results"] is expected_results

    @patch("matchering.album.process")
    def test_config_passed_through(self, mock_process):
        from matchering.defaults import Config

        cfg = Config()
        process_album(
            targets=["/t.wav"],
            reference=REFERENCE,
            results_factory=_noop_results_factory,
            config=cfg,
        )
        assert mock_process.call_args.kwargs["config"] is cfg

    @patch("matchering.album.process")
    def test_default_config_used_when_none(self, mock_process):
        process_album(
            targets=["/t.wav"],
            reference=REFERENCE,
            results_factory=_noop_results_factory,
            config=None,
        )
        passed_config = mock_process.call_args.kwargs["config"]
        assert passed_config is not None
        # Should be a Config instance with default sample rate
        assert passed_config.internal_sample_rate == 44100


# ---------------------------------------------------------------------------
# process_album tests — failures
# ---------------------------------------------------------------------------


class TestProcessAlbumFailures:
    @patch("matchering.album.process")
    def test_failure_recorded_continue_on_failure(self, mock_process):
        call_count = {"n": 0}

        def side_effect(**kwargs):
            call_count["n"] += 1
            if call_count["n"] == 2:
                raise RuntimeError("audio corrupted")

        mock_process.side_effect = side_effect

        result = process_album(
            targets=TARGETS,
            reference=REFERENCE,
            results_factory=_noop_results_factory,
            continue_on_failure=True,
        )

        assert result.total == 3
        assert result.succeeded == 2
        assert result.failed == 1
        assert result.tracks[1].success is False
        assert "audio corrupted" in result.tracks[1].error

    @patch("matchering.album.process")
    def test_stop_on_first_failure(self, mock_process):
        call_count = {"n": 0}

        def side_effect(**kwargs):
            call_count["n"] += 1
            if call_count["n"] == 2:
                raise ValueError("bad format")

        mock_process.side_effect = side_effect

        result = process_album(
            targets=TARGETS,
            reference=REFERENCE,
            results_factory=_noop_results_factory,
            continue_on_failure=False,
        )

        # Only the first two targets were attempted (second one failed)
        assert result.total == 2
        assert result.succeeded == 1
        assert result.failed == 1
        assert mock_process.call_count == 2
        # Third target was never attempted
        attempted = [t.target for t in result.tracks]
        assert TARGETS[2] not in attempted

    @patch("matchering.album.process")
    def test_all_fail_continue_on_failure(self, mock_process):
        mock_process.side_effect = RuntimeError("disk error")

        result = process_album(
            targets=TARGETS,
            reference=REFERENCE,
            results_factory=_noop_results_factory,
            continue_on_failure=True,
        )

        assert result.total == 3
        assert result.succeeded == 0
        assert result.failed == 3
        for t in result.tracks:
            assert t.success is False
            assert "disk error" in t.error

    @patch("matchering.album.process")
    def test_exception_type_captured(self, mock_process):
        mock_process.side_effect = FileNotFoundError("not found")

        result = process_album(
            targets=["/missing.wav"],
            reference=REFERENCE,
            results_factory=_noop_results_factory,
        )
        assert "FileNotFoundError" in result.tracks[0].error
        assert "not found" in result.tracks[0].error


# ---------------------------------------------------------------------------
# process_album tests — validation
# ---------------------------------------------------------------------------


class TestProcessAlbumValidation:
    def test_empty_targets_raises(self):
        with pytest.raises(ValueError, match="non-empty"):
            process_album(
                targets=[],
                reference=REFERENCE,
                results_factory=_noop_results_factory,
            )

    @patch("matchering.album.process")
    def test_empty_results_from_factory_raises(self, mock_process):
        def bad_factory(target):
            return []

        with pytest.raises(ValueError, match="empty list"):
            process_album(
                targets=["/t.wav"],
                reference=REFERENCE,
                results_factory=bad_factory,
            )
        # process should never be called
        mock_process.assert_not_called()

    @patch("matchering.album.process")
    def test_error_stops_iteration_when_not_continuing(self, mock_process):
        """With continue_on_failure=False and empty results from factory,
        the ValueError should stop iteration immediately."""

        call_count = {"n": 0}

        def factory(target):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return [MagicMock()]
            return []  # triggers ValueError inside process_album

        with pytest.raises(ValueError, match="empty list"):
            process_album(
                targets=["/a.wav", "/b.wav", "/c.wav"],
                reference=REFERENCE,
                results_factory=factory,
                continue_on_failure=False,
            )


# ---------------------------------------------------------------------------
# process_album tests — callback
# ---------------------------------------------------------------------------


class TestProcessAlbumCallback:
    @patch("matchering.album.process")
    def test_callback_called_for_each_track(self, mock_process):
        calls = []

        def on_complete(idx, total, track_result):
            calls.append((idx, total, track_result.target, track_result.success))

        process_album(
            targets=TARGETS,
            reference=REFERENCE,
            results_factory=_noop_results_factory,
            on_track_complete=on_complete,
        )

        assert len(calls) == 3
        assert calls[0] == (0, 3, TARGETS[0], True)
        assert calls[1] == (1, 3, TARGETS[1], True)
        assert calls[2] == (2, 3, TARGETS[2], True)

    @patch("matchering.album.process")
    def test_callback_called_on_failure(self, mock_process):
        mock_process.side_effect = RuntimeError("oops")
        calls = []

        def on_complete(idx, total, track_result):
            calls.append((idx, total, track_result.success, track_result.error))

        process_album(
            targets=TARGETS,
            reference=REFERENCE,
            results_factory=_noop_results_factory,
            on_track_complete=on_complete,
        )

        assert len(calls) == 3
        for idx, total, success, error in calls:
            assert total == 3
            assert success is False
            assert "oops" in error

    @patch("matchering.album.process")
    def test_callback_called_before_stop(self, mock_process):
        """Callback fires for the failing track even when stopping early."""
        mock_process.side_effect = RuntimeError("stop here")
        calls = []

        process_album(
            targets=TARGETS,
            reference=REFERENCE,
            results_factory=_noop_results_factory,
            continue_on_failure=False,
            on_track_complete=lambda i, t, r: calls.append(r.target),
        )

        assert calls == [TARGETS[0]]

    @patch("matchering.album.process")
    def test_no_callback_means_no_error(self, mock_process):
        """on_track_complete=None should not raise."""
        result = process_album(
            targets=["/t.wav"],
            reference=REFERENCE,
            results_factory=_noop_results_factory,
            on_track_complete=None,
        )
        assert result.all_succeeded


# ---------------------------------------------------------------------------
# process_album tests — single target
# ---------------------------------------------------------------------------


class TestProcessAlbumSingleTarget:
    @patch("matchering.album.process")
    def test_single_track_success(self, mock_process):
        result = process_album(
            targets=["/only.wav"],
            reference=REFERENCE,
            results_factory=_noop_results_factory,
        )
        assert result.total == 1
        assert result.all_succeeded is True
        assert mock_process.call_count == 1


# ---------------------------------------------------------------------------
# Default results factory tests
# ---------------------------------------------------------------------------


class TestDefaultResultsFactory:
    def test_produces_mastered_suffix(self):
        results = _default_results_factory("/path/to/song.wav")
        assert len(results) == 1
        assert results[0].file == "/path/to/song_mastered.wav"

    def test_handles_no_extension(self):
        results = _default_results_factory("/path/to/song")
        assert len(results) == 1
        assert results[0].file == "/path/to/song_mastered.wav"

    def test_preserves_directory(self):
        results = _default_results_factory("/my/album/track03.flac")
        assert results[0].file.startswith("/my/album/")
