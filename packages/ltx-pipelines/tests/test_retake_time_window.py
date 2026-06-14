"""Tests for the retake CLI time-window pre-check.

Exercises :func:`ltx_pipelines.retake.validate_retake_time_window`, the CLI-stage
guard that rejects an out-of-range ``--start-time`` / ``--end-time`` *before* the
checkpoint is loaded. The focus is the two opposing requirements:

* a legitimate last-frame boundary (``end_time == duration``) must be accepted, and
* an ``end_time`` clearly past the clip (wrong units / typo) must be rejected.

Runs both under pytest and as a plain script (``python3 tests/test_retake_time_window.py``)
so it needs no test framework. It pins this repo's packages onto ``sys.path`` so the
function under edit is the one being tested, even if another copy is installed.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Put this repo's package sources first so we import the code under edit, not a
# globally installed copy of ltx-pipelines/ltx-core.
_REPO_ROOT = Path(__file__).resolve().parents[3]
for _src in sorted((_REPO_ROOT / "packages").glob("*/src")):
    _p = str(_src)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ltx_pipelines.retake import validate_retake_time_window  # noqa: E402

# Representative clips: an integer fps and a fractional NTSC-style fps (23.976),
# whose duration is not exactly representable in float — the boundary case that
# could be falsely rejected by a naive ``end_time > duration`` check.
_CLIPS: dict[str, tuple[int, float]] = {
    "24fps": (97, 24.0),
    "ntsc_23_976": (97, 24000.0 / 1001.0),
}


def _duration(frames: int, fps: float) -> float:
    return frames / fps


def _frame(fps: float) -> float:
    return 1.0 / fps


def _expect_value_error(*args: float) -> None:
    try:
        validate_retake_time_window(*args)
    except ValueError:
        return
    raise AssertionError(f"expected ValueError for args={args}, but none was raised")


# --- windows that must be accepted ------------------------------------------ #


def test_full_clip_boundary_is_accepted() -> None:
    """end_time == duration is the natural "whole clip" value and must pass."""
    for frames, fps in _CLIPS.values():
        validate_retake_time_window(0.0, _duration(frames, fps), frames, fps)


def test_interior_window_is_accepted() -> None:
    for frames, fps in _CLIPS.values():
        validate_retake_time_window(0.5, _duration(frames, fps) - _frame(fps), frames, fps)


def test_within_one_frame_tolerance_is_accepted() -> None:
    """A sub-frame overshoot (float rounding of the last-frame boundary) must pass."""
    for frames, fps in _CLIPS.values():
        validate_retake_time_window(0.0, _duration(frames, fps) + 0.5 * _frame(fps), frames, fps)


# --- windows that must be rejected ------------------------------------------ #


def test_end_time_far_beyond_video_is_rejected() -> None:
    """The reported bug: --end-time well past the clip should fail fast."""
    frames, fps = _CLIPS["24fps"]  # duration ~4.04s
    _expect_value_error(0.0, 40.0, frames, fps)


def test_end_time_just_past_tolerance_is_rejected() -> None:
    for frames, fps in _CLIPS.values():
        _expect_value_error(0.0, _duration(frames, fps) + 2.0 * _frame(fps), frames, fps)


def test_inverted_window_is_rejected() -> None:
    frames, fps = _CLIPS["24fps"]
    _expect_value_error(3.0, 2.0, frames, fps)


def test_empty_window_is_rejected() -> None:
    frames, fps = _CLIPS["24fps"]
    _expect_value_error(2.0, 2.0, frames, fps)


def test_negative_start_is_rejected() -> None:
    frames, fps = _CLIPS["24fps"]
    _expect_value_error(-1.0, 2.0, frames, fps)


def test_nonpositive_fps_is_rejected() -> None:
    _expect_value_error(0.0, 2.0, 97, 0.0)


def _run_all() -> int:
    tests = sorted((name, fn) for name, fn in globals().items() if name.startswith("test_") and callable(fn))
    failures = 0
    for name, fn in tests:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"FAIL  {name}: {type(exc).__name__}: {exc}")
        else:
            print(f"ok    {name}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return failures


if __name__ == "__main__":
    raise SystemExit(1 if _run_all() else 0)
