#!/usr/bin/env python3
"""Lightweight verification script for the retake CLI time-window pre-check.

Run directly:  python3 scripts/verify_time_window_check.py

The validate_time_window() function is copied verbatim from
ltx_pipelines/retake.py so this script works without the full package
installed.  Keep them in sync.
"""

from __future__ import annotations

import sys
import traceback

# ---------------------------------------------------------------------------
# Copy of the validation logic from retake.py (keep in sync!)
# ---------------------------------------------------------------------------
_TIME_EPS = 1e-6


def validate_time_window(
    start_time: float,
    end_time: float,
    num_frames: int,
    fps: float,
) -> float:
    duration = num_frames / fps
    if start_time < -_TIME_EPS:
        raise ValueError(
            f"start_time ({start_time:.6f}s) must be >= 0. "
            f"Video duration is {duration:.6f}s ({num_frames} frames @ {fps:.3f} fps)."
        )
    if end_time <= _TIME_EPS:
        raise ValueError(
            f"end_time ({end_time:.6f}s) must be > 0. "
            f"Video duration is {duration:.6f}s ({num_frames} frames @ {fps:.3f} fps)."
        )
    if end_time > duration + _TIME_EPS:
        raise ValueError(
            f"end_time ({end_time:.6f}s) exceeds video duration "
            f"({duration:.6f}s = {num_frames} frames @ {fps:.3f} fps). "
            f"Clamp --end-time to at most {duration:.6f}s."
        )
    if start_time > duration + _TIME_EPS:
        raise ValueError(
            f"start_time ({start_time:.6f}s) exceeds video duration "
            f"({duration:.6f}s = {num_frames} frames @ {fps:.3f} fps)."
        )
    return duration


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------
passed = 0
failed = 0


def _expect_ok(label: str, start: float, end: float, frames: int, fps: float) -> None:
    global passed, failed
    try:
        dur = validate_time_window(start, end, frames, fps)
        print(f"  PASS  {label}  (duration={dur:.6f}s)")
        passed += 1
    except ValueError as exc:
        print(f"  FAIL  {label}  — unexpected ValueError: {exc}")
        failed += 1


def _expect_err(label: str, start: float, end: float, frames: int, fps: float) -> None:
    global passed, failed
    try:
        validate_time_window(start, end, frames, fps)
        print(f"  FAIL  {label}  — expected ValueError but none raised")
        failed += 1
    except ValueError as exc:
        print(f"  PASS  {label}  (got: {exc})")
        passed += 1


# ---------------------------------------------------------------------------
# Test cases
# ---------------------------------------------------------------------------
# Standard video: 97 frames @ 24 fps  →  duration ≈ 4.041667s
FRAMES, FPS = 97, 24.0

print("=== Valid windows (should NOT raise) ===")

_expect_ok("normal interior window", 1.0, 3.0, FRAMES, FPS)
_expect_ok("start at 0", 0.0, 2.0, FRAMES, FPS)
_expect_ok(
    "end at exact video duration (last-frame boundary — must not be rejected)",
    0.0,
    FRAMES / FPS,
    FRAMES,
    FPS,
)
_expect_ok(
    "end at duration with tiny float rounding (within eps)",
    0.0,
    FRAMES / FPS + 5e-7,  # half of _TIME_EPS
    FRAMES,
    FPS,
)
_expect_ok("very small window at start", 0.0, 0.04, FRAMES, FPS)
_expect_ok("window near the end", 3.5, 4.0, FRAMES, FPS)

# Clean frame rate: 120 frames @ 30 fps  →  duration = 4.0s exactly
_expect_ok("exact boundary @ 30fps", 0.0, 4.0, 120, 30.0)
_expect_ok("start == end at boundary (start < end checked elsewhere)", 4.0, 4.0, 120, 30.0)

print()
print("=== Invalid windows (should raise ValueError) ===")

_expect_err(
    "end_time exceeds duration (original bug)",
    0.0,
    5.0,  # 5s > 4.04s
    FRAMES,
    FPS,
)
_expect_err(
    "end_time far beyond duration",
    0.0,
    100.0,
    FRAMES,
    FPS,
)
_expect_err("negative start_time", -1.0, 2.0, FRAMES, FPS)
_expect_err("end_time is zero", 0.0, 0.0, FRAMES, FPS)
_expect_err("end_time is negative", 0.0, -1.0, FRAMES, FPS)
_expect_err("start_time beyond duration", 5.0, 6.0, FRAMES, FPS)
_expect_err(
    "end_time exceeds duration by more than eps",
    0.0,
    FRAMES / FPS + 1e-4,  # 0.1ms past — beyond eps
    FRAMES,
    FPS,
)

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
print()
total = passed + failed
print(f"Results: {passed}/{total} passed" + (f", {failed} FAILED" if failed else " — all OK"))
sys.exit(1 if failed else 0)
