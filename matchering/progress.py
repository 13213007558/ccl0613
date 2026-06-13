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

from typing import Callable, Dict

# Public type of the optional progress callback users can pass to ``process``.
# It is called as ``callback(percentage, stage)`` where ``percentage`` is a
# stable integer in the range [0, 100] and ``stage`` is one of the stable
# stage-name constants defined below.
ProgressCallback = Callable[[int, str], None]

# Internal type: a reporter takes a stage name and forwards the matching
# percentage to the user callback (or does nothing).
StageReporter = Callable[[str], None]

# Stable stage names. These strings are part of the public contract and must
# not change, since UIs may key off them (e.g. to localize stage labels).
LOADING = "loading"
MATCHING_LEVELS = "matching_levels"
MATCHING_FREQUENCIES = "matching_frequencies"
CORRECTING_LEVELS = "correcting_levels"
FINALIZING = "finalizing"
EXPORTING = "exporting"
MAKING_PREVIEW = "making_preview"
COMPLETED = "completed"

# Coarse-grained, fixed percentage for each stage. The values are intentionally
# approximate (they do not reflect real elapsed time) but they are stable and
# strictly increasing in emission order, so a UI progress bar only ever moves
# forward. The preview stage simply slots in between exporting and completed; on
# the normal-results path it is never emitted, so percentages for every shared
# stage stay identical across both paths.
STAGE_PERCENTAGES: Dict[str, int] = {
    LOADING: 0,
    MATCHING_LEVELS: 15,
    MATCHING_FREQUENCIES: 30,
    CORRECTING_LEVELS: 50,
    FINALIZING: 70,
    EXPORTING: 85,
    MAKING_PREVIEW: 93,
    COMPLETED: 100,
}


def _noop_report(stage: str) -> None:
    pass


def make_reporter(callback: ProgressCallback = None) -> StageReporter:
    """Build a stage reporter from an optional user callback.

    When ``callback`` is ``None`` a no-op reporter is returned, so the
    processing pipeline behaves exactly as before. Otherwise the returned
    reporter looks up the stable percentage for the given stage and forwards
    ``(percentage, stage)`` to the callback.
    """
    if callback is None:
        return _noop_report

    def report(stage: str) -> None:
        callback(STAGE_PERCENTAGES[stage], stage)

    return report
