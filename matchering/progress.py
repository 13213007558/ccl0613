# -*- coding: utf-8 -*-

"""
Matchering Progress
~~~~~~~~~~~~~~~~~~~~~~

Optional coarse-grained progress reporting for the Matchering processing
pipeline. The callback is entirely opt-in; when not supplied, the pipeline
behaves identically to before.

Stage names and their associated percentages are **fixed** so that UI
consumers always see a stable, monotonically increasing sequence regardless
of audio length or hardware speed.

:copyright: (C) 2016-2022 Sergree
:license: GPLv3, see LICENSE for more details.
"""

from typing import Callable, Optional


# Type alias for the progress callback.
# Arguments:
#   stage  - short snake_case identifier for the current stage
#   percent - integer in [0, 100], monotonically non-decreasing
ProgressCallback = Callable[[str, int], None]


# Fixed stage -> percentage mapping.
# The values are chosen to reflect typical relative wall-clock weight while
# staying deterministic. "completed" is always 100.
STAGE_PERCENTS = (
    ("loading",             0),
    ("matching_levels",    15),
    ("matching_frequencies", 35),
    ("correcting_levels",  55),
    ("finalizing",         70),
    ("exporting",          80),
    ("making_previews",    90),
    ("completed",         100),
)

# Expose a fast lookup: stage_name -> percent
STAGE_PERCENT_MAP = dict(STAGE_PERCENTS)


class ProgressReporter:
    """Thin wrapper that turns ``on_progress`` into safe, validated calls.

    If *on_progress* is ``None`` every method is a no-op, keeping the hot
    path branch-free for callers.
    """

    __slots__ = ("_callback", "_last_percent")

    def __init__(self, on_progress: Optional[ProgressCallback] = None):
        self._callback = on_progress
        self._last_percent = -1

    @property
    def enabled(self) -> bool:
        return self._callback is not None

    def report(self, stage: str) -> None:
        """Report that *stage* has just begun (or is about to begin)."""
        if self._callback is None:
            return
        percent = STAGE_PERCENT_MAP.get(stage)
        if percent is None:
            # Unknown stages are silently ignored to keep the public
            # surface stable if new stages are added later.
            return
        # Guarantee monotonicity even if stages are reported out of order
        # (should not happen, but defense-in-depth).
        if percent < self._last_percent:
            percent = self._last_percent
        else:
            self._last_percent = percent
        try:
            self._callback(stage, percent)
        except Exception:
            # A misbehaving callback must never break the pipeline.
            pass
