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
from typing import Callable, Iterable

from .defaults import Config
from .log import debug
from .core import process


@dataclass
class TrackResult:
    """Outcome of processing a single album track.

    Attributes:
        target: The target file path that was processed.
        results: The list of ``Result`` objects requested for this track.
        success: ``True`` if processing finished without raising.
        error: The exception raised while processing, or ``None`` on success.
    """

    target: str
    results: list
    success: bool
    error: Exception | None = None

    @property
    def error_message(self) -> str:
        """A human-readable error string, or an empty string on success."""
        return "" if self.error is None else str(self.error)


@dataclass
class AlbumResult:
    """Aggregated outcome of processing an album with a shared reference.

    Iterating over an ``AlbumResult`` yields its ``TrackResult`` items in the
    order they were processed, and ``len(...)`` returns how many tracks were
    attempted.
    """

    tracks: list = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.tracks)

    def __iter__(self):
        return iter(self.tracks)

    @property
    def succeeded(self) -> list:
        """The tracks that were processed successfully."""
        return [track for track in self.tracks if track.success]

    @property
    def failed(self) -> list:
        """The tracks that failed to process."""
        return [track for track in self.tracks if not track.success]

    @property
    def all_succeeded(self) -> bool:
        """``True`` when every attempted track succeeded (also for an empty album)."""
        return all(track.success for track in self.tracks)

    def summary(self) -> str:
        """A multi-line, human-readable per-track success/failure report."""
        ok = len(self.succeeded)
        total = len(self.tracks)
        lines = [f"Album processing summary: {ok}/{total} succeeded"]
        for track in self.tracks:
            if track.success:
                lines.append(f"  [OK]     {track.target}")
            else:
                lines.append(f"  [FAILED] {track.target}: {track.error_message}")
        return "\n".join(lines)


def process_album(
    targets: Iterable[str],
    reference: str,
    results_factory: Callable[[str], list],
    config: Config = None,
    stop_on_error: bool = False,
) -> AlbumResult:
    """Master a batch of target tracks against a single shared reference.

    This is a thin, library-level orchestration helper around :func:`process`.
    Each target is loaded and processed independently against the same
    ``reference``, so the whole album is matched to one sonic template. Tracks
    are processed one by one, in order.

    The output files for each track are produced by ``results_factory``, which
    is called once per target with that target's path and must return a list of
    :class:`~matchering.results.Result` objects (e.g. ``[mg.pcm16(out_path)]``).
    Deriving distinct output paths per track keeps the helper free of any file
    naming policy. For example::

        import os
        import matchering as mg

        def results_for(target):
            name = os.path.splitext(os.path.basename(target))[0]
            return [mg.pcm16(os.path.join("out", f"{name}_master.wav"))]

        album = mg.process_album(
            targets=["01.wav", "02.wav", "03.wav"],
            reference="reference.wav",
            results_factory=results_for,
        )
        print(album.summary())

    Failures are isolated per track: if processing a target raises (including
    errors raised by ``results_factory``), the exception is recorded on that
    track's :class:`TrackResult` instead of propagating.

    Args:
        targets: The target tracks to master (any iterable of file paths).
        reference: The single reference track shared by every target.
        results_factory: Maps a target path to the list of ``Result`` outputs
            for that target. Called once per target.
        config: Optional :class:`~matchering.defaults.Config`. When omitted, the
            default configuration is used.
        stop_on_error: When ``False`` (the default), processing continues after
            a track fails so the rest of the album is still produced. When
            ``True``, processing stops at the first failure and the returned
            :class:`AlbumResult` contains only the tracks attempted so far (the
            failed one last).

    Returns:
        An :class:`AlbumResult` with one :class:`TrackResult` per attempted
        track, in processing order.
    """
    targets = list(targets)
    cfg = config if config is not None else Config()

    debug(
        f"Processing album: {len(targets)} target(s) "
        f"against the reference '{reference}'"
    )

    tracks: list = []
    for index, target in enumerate(targets, start=1):
        debug(f"Album track {index}/{len(targets)}: '{target}'")
        results: list = []
        try:
            results = results_factory(target)
            process(target, reference, results, cfg)
        except Exception as error:
            debug(f"Album track failed: '{target}': {error}")
            tracks.append(
                TrackResult(
                    target=target, results=results, success=False, error=error
                )
            )
            if stop_on_error:
                debug("stop_on_error is set, aborting the rest of the album")
                break
        else:
            tracks.append(
                TrackResult(target=target, results=results, success=True)
            )

    return AlbumResult(tracks=tracks)
