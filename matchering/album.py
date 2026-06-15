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

import os
from dataclasses import dataclass, field
from typing import Callable, List, Optional

from .core import process
from .defaults import Config
from .results import Result


@dataclass
class TrackResult:
    """Outcome of processing a single target track."""

    target: str
    success: bool
    error: Optional[str] = None

    def __repr__(self) -> str:
        status = "OK" if self.success else f"FAIL: {self.error}"
        return f"TrackResult({self.target!r}, {status})"


@dataclass
class AlbumResult:
    """Aggregated outcome of an album (batch) mastering run."""

    tracks: List[TrackResult] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.tracks)

    @property
    def succeeded(self) -> int:
        return sum(1 for t in self.tracks if t.success)

    @property
    def failed(self) -> int:
        return self.total - self.succeeded

    @property
    def all_succeeded(self) -> bool:
        return self.failed == 0 and self.total > 0

    def summary(self) -> str:
        lines = [
            f"Album processing Complete: {self.succeeded}/{self.total} succeeded",
        ]
        for t in self.tracks:
            icon = "+" if t.success else "x"
            detail = "" if t.success else f"  -> {t.error}"
            lines.append(f"  [{icon}] {t.target}{detail}")
        return "\n".join(lines)

    def __repr__(self) -> str:
        return (
            f"AlbumResult(total={self.total}, "
            f"succeeded={self.succeeded}, failed={self.failed})"
        )


def _default_results_factory(target: str) -> List[Result]:
    """Default results factory: produces a single PCM-16 WAV next to the target
    with a ``_mastered`` suffix.

    This is intentionally simple -- callers should supply their own factory for
    real-world usage.
    """
    from .results import pcm16  # local import to avoid circular at module level

    base, ext = os.path.splitext(target)
    return [pcm16(f"{base}_mastered{ext or '.wav'}")]


def process_album(
    targets: List[str],
    reference: str,
    results_factory: Optional[Callable[[str], List[Result]]] = None,
    config: Config = None,
    continue_on_failure: bool = True,
    on_track_complete: Optional[Callable[[int, int, TrackResult], None]] = None,
) -> AlbumResult:
    """Process multiple target tracks against a single reference (album mastering).

    Each target is mastered independently via :func:`matchering.process`,
    sharing the same *reference* and *config*.  The function returns an
    :class:`AlbumResult` summarising which tracks succeeded and which failed.

    Parameters
    ----------
    targets:
        List of file paths to the "dry" tracks to be mastered.
    reference:
        File path to the "wet" reference track that all targets are matched to.
    results_factory:
        A callable ``(target_path) -> List[Result]`` that produces the output
        specifications for each target.  Defaults to writing a single
        ``<target>_mastered.wav`` next to the source file.
    config:
        Processing configuration.  When *None* a default :class:`Config` is
        used.
    continue_on_failure:
        If *True* (default), a failing track is recorded and processing
        continues with the next target.  If *False*, processing stops at the
        first failure and the remaining targets are skipped.
    on_track_complete:
        Optional callback ``(index, total, track_result)`` invoked after each
        track (whether it succeeded or failed).  Useful for progress reporting.

    Returns
    -------
    AlbumResult
        Contains a :class:`TrackResult` for every target that was attempted.

    Raises
    ------
    ValueError
        If *targets* is empty or *results_factory* returns an empty list for
        any target.
    """
    if not targets:
        raise ValueError("targets must be a non-empty list")

    if results_factory is None:
        results_factory = _default_results_factory

    if config is None:
        config = Config()

    album_result = AlbumResult()
    total = len(targets)

    for idx, target in enumerate(targets):
        # Validate the factory output — these errors are caller bugs and
        # should propagate rather than be silently recorded.
        results = results_factory(target)
        if not results:
            raise ValueError(
                f"results_factory returned an empty list for target: {target}"
            )

        try:
            process(
                target=target,
                reference=reference,
                results=results,
                config=config,
            )
            track_result = TrackResult(target=target, success=True)
        except Exception as exc:
            track_result = TrackResult(
                target=target,
                success=False,
                error=f"{type(exc).__name__}: {exc}",
            )

        album_result.tracks.append(track_result)

        if on_track_complete is not None:
            on_track_complete(idx, total, track_result)

        if not track_result.success and not continue_on_failure:
            break

    return album_result
