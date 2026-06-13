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

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Set

from .codes import Code


class Level(str, Enum):
    """Structured log level, stable for frontend consumers."""

    INFO = "info"
    WARNING = "warning"
    DEBUG = "debug"


@dataclass(frozen=True)
class LogEvent:
    """Immutable structured event dispatched to ``event_handler``.

    Attributes
    ----------
    code : int | None
        Four-digit :class:`Code` value (``None`` for raw debug strings).
    level : str
        One of :class:`Level` values: ``"info"``, ``"warning"``, ``"debug"``.
    message : str
        Human-readable explanation text (already resolved via *show_codes*).
    timestamp : str
        ISO-8601 UTC timestamp of the event.
    """

    code: Optional[int]
    level: str
    message: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# ---------------------------------------------------------------------------
# Code-category helpers — stable sets for web-queue progress / warning logic
# ---------------------------------------------------------------------------

_PROGRESS_CODES: Set[int] = {
    Code.INFO_UPLOADING,
    Code.INFO_WAITING,
    Code.INFO_LOADING,
    Code.INFO_MATCHING_LEVELS,
    Code.INFO_MATCHING_FREQS,
    Code.INFO_CORRECTING_LEVELS,
    Code.INFO_FINALIZING,
    Code.INFO_EXPORTING,
    Code.INFO_MAKING_PREVIEWS,
    Code.INFO_COMPLETED,
}

_WARNING_CODES: Set[int] = {
    Code.WARNING_TARGET_IS_CLIPPING,
    Code.WARNING_TARGET_LIMITER_IS_APPLIED,
    Code.WARNING_TARGET_IS_RESAMPLED,
    Code.WARNING_TARGET_IS_LOSSY,
}


def progress_codes() -> Set[int]:
    """Return the set of 4-digit codes that represent pipeline progress steps."""
    return set(_PROGRESS_CODES)


def warning_codes() -> Set[int]:
    """Return the set of 4-digit codes that represent user-facing warnings."""
    return set(_WARNING_CODES)


def is_progress(code: int) -> bool:
    """Return ``True`` if *code* is a pipeline-progress code."""
    return code in _PROGRESS_CODES


def is_warning(code: int) -> bool:
    """Return ``True`` if *code* is a warning code."""
    return code in _WARNING_CODES
