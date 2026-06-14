"""Unit tests for LipDub reference-window resolution (pure logic; no models/media needed)."""

from __future__ import annotations

import pytest

from ltx_pipelines.lipdub import ReferenceWindow, _resolve_reference_window


def test_default_window_uses_whole_clip() -> None:
    # 241 is already 8k+1 (8*30+1), so it snaps to itself.
    window = _resolve_reference_window(total_frames=241, fps=24.0, start_time=0.0, max_duration=None)
    assert window == ReferenceWindow(
        start_frame=0, num_frames=241, audio_start_time=0.0, audio_max_duration=None
    )


def test_mid_segment_trims_and_snaps_frames_and_aligns_audio() -> None:
    # start=1s @30fps -> frame 30; 1s window -> 30 frames -> snaps down to 25 (8*3+1).
    window = _resolve_reference_window(total_frames=300, fps=30.0, start_time=1.0, max_duration=1.0)
    assert window.start_frame == 30
    assert window.num_frames == 25
    # Audio window matches the decoded, snapped video span exactly.
    assert window.audio_start_time == pytest.approx(1.0)
    assert window.audio_max_duration == pytest.approx(25 / 30)


def test_duration_longer_than_available_clamps_to_remaining_frames() -> None:
    # From 5s in a 10s clip only 50 frames remain; a huge duration clamps to that (snaps to 49).
    window = _resolve_reference_window(total_frames=100, fps=10.0, start_time=5.0, max_duration=100.0)
    assert window.num_frames == 49
    assert window.audio_start_time == pytest.approx(5.0)
    assert window.audio_max_duration == pytest.approx(49 / 10)


def test_window_at_minimum_length_is_accepted() -> None:
    # 0.9s @10fps -> 9 frames -> snaps to 9 (the minimum valid 8k+1 clip).
    window = _resolve_reference_window(total_frames=100, fps=10.0, start_time=0.0, max_duration=0.9)
    assert window.num_frames == 9
    assert window.audio_max_duration == pytest.approx(9 / 10)


def test_start_at_or_beyond_end_raises() -> None:
    with pytest.raises(ValueError, match="at or beyond"):
        _resolve_reference_window(total_frames=10, fps=10.0, start_time=1.0, max_duration=None)


def test_window_too_short_raises() -> None:
    with pytest.raises(ValueError, match="too short"):
        _resolve_reference_window(total_frames=300, fps=30.0, start_time=0.0, max_duration=0.1)


def test_negative_start_raises() -> None:
    with pytest.raises(ValueError, match="must be >= 0"):
        _resolve_reference_window(total_frames=300, fps=30.0, start_time=-1.0, max_duration=None)


@pytest.mark.parametrize("bad_duration", [0.0, -2.0])
def test_non_positive_duration_raises(bad_duration: float) -> None:
    with pytest.raises(ValueError, match="must be > 0"):
        _resolve_reference_window(total_frames=300, fps=30.0, start_time=0.0, max_duration=bad_duration)


@pytest.mark.parametrize(("total_frames", "fps"), [(0, 30.0), (300, 0.0)])
def test_invalid_metadata_raises(total_frames: int, fps: float) -> None:
    with pytest.raises(ValueError, match="invalid reference metadata"):
        _resolve_reference_window(total_frames=total_frames, fps=fps, start_time=0.0, max_duration=None)
