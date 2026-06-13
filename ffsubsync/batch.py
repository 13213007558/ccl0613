# -*- coding: utf-8 -*-
"""Resumable batch synchronization for series directories.

Scans a directory for video files, auto-detects matching subtitles, and syncs
each pair while tracking progress in a JSON manifest.  Entries that already
succeeded (and whose inputs have not changed) are skipped on re-runs, so an
interrupted batch can be resumed safely.

Usage from the CLI::

    ffs /path/to/series/ --batch
    ffs /path/to/series/ --batch --force       # ignore manifest, re-sync all
    ffs /path/to/series/ --batch --recursive    # descend into sub-directories
"""
import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from ffsubsync.constants import SUBTITLE_EXTENSIONS

logger: logging.Logger = logging.getLogger(__name__)

# Video container extensions we recognise when scanning a directory.
VIDEO_EXTENSIONS: Tuple[str, ...] = (
    "mkv", "mp4", "avi", "mov", "wmv", "flv", "webm", "m4v", "ts", "mpg", "mpeg",
)

# Manifest schema version -- bump if the format changes incompatibly.
MANIFEST_VERSION: int = 1

# Valid status values for a manifest entry.
STATUS_PENDING: str = "pending"
STATUS_SUCCESS: str = "success"
STATUS_FAILED: str = "failed"
STATUS_SKIPPED: str = "skipped"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _mtime(path: str) -> Optional[float]:
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


# ---------------------------------------------------------------------------
# Directory scanning
# ---------------------------------------------------------------------------

def _is_video(path: str) -> bool:
    ext = os.path.splitext(path)[1].lstrip(".")
    return ext.lower() in VIDEO_EXTENSIONS


def _is_subtitle(path: str) -> bool:
    ext = os.path.splitext(path)[1].lstrip(".")
    return ext.lower() in SUBTITLE_EXTENSIONS


def scan_directory(
    directory: str,
    recursive: bool = False,
) -> List[Tuple[str, List[str]]]:
    """Return ``(video_path, [subtitle_paths, ...])`` pairs found in *directory*.

    Only subtitle files whose stem matches the video's stem (with an optional
    language suffix separated by ``.``) are paired -- the same logic that
    :func:`ffsubsync.ffsubsync._detect_srtin_from_reference` uses.  Previously
    synced outputs (``*.synced.srt``) are excluded so re-runs are idempotent.

    Parameters
    ----------
    directory:
        Root directory to scan.
    recursive:
        If True, descend into sub-directories (useful for
        ``Series/Season 01/``, ``Series/Season 02/`` layouts).

    Returns
    -------
    list of (str, list of str)
        Sorted list of ``(video, [subtitles])`` tuples.  Videos with no
        matching subtitles are still included (with an empty list) so the
        manifest can record them as "skipped".
    """
    pairs: Dict[str, List[str]] = {}

    if recursive:
        walker = os.walk(directory)
    else:
        # Simulate os.walk for a single level.
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            names = []
        walker = iter([(directory, [], names)])

    for dirpath, _dirnames, filenames in walker:
        videos_in_dir: List[str] = []
        subtitles_in_dir: List[str] = []
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            if _is_video(name):
                videos_in_dir.append(full)
            elif _is_subtitle(name):
                subtitles_in_dir.append(full)

        for video in videos_in_dir:
            video_stem = os.path.splitext(os.path.basename(video))[0]
            video_abs = os.path.abspath(video)
            matched_subs: List[str] = []
            for sub in subtitles_in_dir:
                sub_name = os.path.basename(sub)
                if sub_name.endswith(".synced.srt"):
                    continue
                sub_stem = os.path.splitext(sub_name)[0]
                if sub_stem != video_stem and not sub_stem.startswith(video_stem + "."):
                    continue
                matched_subs.append(os.path.abspath(sub))
            pairs[video_abs] = sorted(matched_subs)

    return sorted(pairs.items())


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------

def _entry_key(reference: str, srtin: str) -> str:
    """Stable manifest key from a (reference, srtin) pair.

    Uses absolute paths so the same pair always maps to the same key
    regardless of cwd.
    """
    return "{}::{}".format(os.path.abspath(reference), os.path.abspath(srtin))


class BatchManifest:
    """Read / write / query the JSON manifest that tracks batch progress.

    The manifest is written atomically (write-to-tmp + rename) so a crash
    mid-write never corrupts it.
    """

    def __init__(self, path: str) -> None:
        self.path: str = os.path.abspath(path)
        self._data: Dict[str, Any] = {
            "version": MANIFEST_VERSION,
            "created": _now_iso(),
            "updated": _now_iso(),
            "entries": {},
        }

    # -- I/O -----------------------------------------------------------------

    def load(self) -> "BatchManifest":
        """Load an existing manifest from disk (no-op if missing or corrupt)."""
        if not os.path.isfile(self.path):
            return self
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and data.get("version") == MANIFEST_VERSION:
                self._data = data
            else:
                logger.warning(
                    "manifest %s has incompatible version; starting fresh", self.path
                )
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("could not read manifest %s: %s; starting fresh", self.path, exc)
        return self

    def save(self) -> None:
        """Atomically write the manifest to disk."""
        self._data["updated"] = _now_iso()
        dirpath = os.path.dirname(self.path) or "."
        os.makedirs(dirpath, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=dirpath, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            # Atomic on POSIX; on Windows this may fail if target exists, so
            # remove it first.
            if os.name == "nt" and os.path.exists(self.path):
                os.remove(self.path)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- Queries -------------------------------------------------------------

    def get_entry(self, reference: str, srtin: str) -> Optional[Dict[str, Any]]:
        key = _entry_key(reference, srtin)
        return self._data["entries"].get(key)

    def is_up_to_date(self, reference: str, srtin: str, srtout: str) -> bool:
        """Return True if the entry succeeded and no input/output is stale."""
        entry = self.get_entry(reference, srtin)
        if entry is None or entry.get("status") != STATUS_SUCCESS:
            return False
        if not os.path.isfile(srtout):
            return False
        ref_mtime = _mtime(reference)
        srt_mtime = _mtime(srtin)
        out_mtime = _mtime(srtout)
        if ref_mtime is None or srt_mtime is None or out_mtime is None:
            return False
        # Consider stale if any input is newer than the recorded mtime, or the
        # output is missing / older than an input.
        if ref_mtime > entry.get("mtime_reference", 0):
            return False
        if srt_mtime > entry.get("mtime_srtin", 0):
            return False
        if out_mtime < max(ref_mtime, srt_mtime):
            return False
        return True

    # -- Mutations -----------------------------------------------------------

    def record_pending(self, reference: str, srtin: str, srtout: str) -> None:
        key = _entry_key(reference, srtin)
        self._data["entries"][key] = {
            "reference": os.path.abspath(reference),
            "srtin": os.path.abspath(srtin),
            "srtout": os.path.abspath(srtout),
            "status": STATUS_PENDING,
            "offset_seconds": None,
            "framerate_scale_factor": None,
            "error": None,
            "mtime_reference": _mtime(reference),
            "mtime_srtin": _mtime(srtin),
            "mtime_srtout": None,
        }

    def record_success(
        self,
        reference: str,
        srtin: str,
        srtout: str,
        offset_seconds: Optional[float],
        framerate_scale_factor: Optional[float],
    ) -> None:
        key = _entry_key(reference, srtin)
        self._data["entries"][key] = {
            "reference": os.path.abspath(reference),
            "srtin": os.path.abspath(srtin),
            "srtout": os.path.abspath(srtout),
            "status": STATUS_SUCCESS,
            "offset_seconds": offset_seconds,
            "framerate_scale_factor": framerate_scale_factor,
            "error": None,
            "mtime_reference": _mtime(reference),
            "mtime_srtin": _mtime(srtin),
            "mtime_srtout": _mtime(srtout),
        }

    def record_failure(self, reference: str, srtin: str, srtout: str, error: str) -> None:
        key = _entry_key(reference, srtin)
        self._data["entries"][key] = {
            "reference": os.path.abspath(reference),
            "srtin": os.path.abspath(srtin),
            "srtout": os.path.abspath(srtout),
            "status": STATUS_FAILED,
            "offset_seconds": None,
            "framerate_scale_factor": None,
            "error": error,
            "mtime_reference": _mtime(reference),
            "mtime_srtin": _mtime(srtin),
            "mtime_srtout": None,
        }

    def record_skipped(self, reference: str, srtin: str, srtout: str, reason: str) -> None:
        key = _entry_key(reference, srtin)
        self._data["entries"][key] = {
            "reference": os.path.abspath(reference),
            "srtin": os.path.abspath(srtin),
            "srtout": os.path.abspath(srtout),
            "status": STATUS_SKIPPED,
            "offset_seconds": None,
            "framerate_scale_factor": None,
            "error": reason,
            "mtime_reference": _mtime(reference),
            "mtime_srtin": _mtime(srtin),
            "mtime_srtout": None,
        }

    # -- Summary -------------------------------------------------------------

    @property
    def entries(self) -> Dict[str, Dict[str, Any]]:
        return self._data["entries"]

    def summary(self) -> Dict[str, int]:
        counts: Dict[str, int] = {
            STATUS_SUCCESS: 0,
            STATUS_FAILED: 0,
            STATUS_SKIPPED: 0,
            STATUS_PENDING: 0,
        }
        for entry in self._data["entries"].values():
            status = entry.get("status", STATUS_PENDING)
            counts[status] = counts.get(status, 0) + 1
        return counts


# ---------------------------------------------------------------------------
# Batch orchestration
# ---------------------------------------------------------------------------

def _build_single_args(
    base_args: "import argparse; argparse.Namespace",  # noqa: F722
    reference: str,
    srtin: str,
    srtout: str,
) -> "argparse.Namespace":
    """Clone *base_args* and override reference / srtin / srtout for one pair."""
    import argparse

    ns = argparse.Namespace(**vars(base_args))
    ns.reference = reference
    ns.srtin = [srtin]
    ns.srtout = srtout
    # Disable batch mode for the individual sync call.
    ns.batch = False
    ns.force = False
    ns.manifest = None
    ns.recursive = False
    # Auto-detection should not kick in for individual calls.
    ns.auto_srtout = False
    return ns


def batch_sync(
    args: "argparse.Namespace",  # noqa: F821
    force: bool = False,
    manifest_path: Optional[str] = None,
    recursive: bool = False,
) -> Dict[str, Any]:
    """Run a resumable batch sync over a directory of video episodes.

    Parameters
    ----------
    args:
        Parsed CLI namespace.  ``args.reference`` is treated as the directory
        to scan.
    force:
        If True, ignore manifest and re-sync every pair.
    manifest_path:
        Where to store the manifest.  Defaults to
        ``<directory>/.ffsubsync-manifest.json``.
    recursive:
        Scan sub-directories too.

    Returns
    -------
    dict
        ``{"retval": int, "summary": {...}}`` -- retval is 0 when every entry
        succeeded or was skipped, 1 if any entry failed.
    """
    from ffsubsync.ffsubsync import run as _run_single

    directory = args.reference
    if not os.path.isdir(directory):
        logger.error("batch mode requires a directory reference, got: %s", directory)
        return {"retval": 1, "summary": {}}

    if manifest_path is None:
        manifest_path = os.path.join(directory, ".ffsubsync-manifest.json")

    manifest = BatchManifest(manifest_path)
    if not force:
        manifest.load()

    pairs = scan_directory(directory, recursive=recursive)
    if not pairs:
        logger.warning("no video files found in %s", directory)
        return {"retval": 0, "summary": manifest.summary()}

    total = sum(len(subs) for _, subs in pairs)
    # Also count videos with zero subtitles (they'll be skipped).
    videos_without_subs = sum(1 for _, subs in pairs if not subs)
    logger.info(
        "batch scan: %d video(s), %d subtitle pair(s) (%d video(s) with no subtitles)",
        len(pairs), total, videos_without_subs,
    )

    idx = 0
    for video, subtitles in pairs:
        if not subtitles:
            logger.info("no subtitles found for %s; skipping", os.path.basename(video))
            continue

        for srtin in subtitles:
            idx += 1
            srtout = "{}.synced.srt".format(os.path.splitext(srtin)[0])
            label = "{} -> {}".format(
                os.path.basename(srtin), os.path.basename(srtout)
            )

            if not force and manifest.is_up_to_date(video, srtin, srtout):
                logger.info("[%d/%d] %s: up-to-date, skipping", idx, total, label)
                manifest.record_skipped(video, srtin, srtout, "up-to-date")
                manifest.save()
                continue

            logger.info("[%d/%d] syncing %s ...", idx, total, label)
            manifest.record_pending(video, srtin, srtout)
            manifest.save()

            single_args = _build_single_args(args, video, srtin, srtout)
            try:
                result = _run_single(single_args)
                if result.get("retval", 1) == 0 and result.get("sync_was_successful"):
                    manifest.record_success(
                        video, srtin, srtout,
                        offset_seconds=result.get("offset_seconds"),
                        framerate_scale_factor=result.get("framerate_scale_factor"),
                    )
                    logger.info("[%d/%d] %s: success", idx, total, label)
                else:
                    error_msg = "sync returned retval={}".format(result.get("retval"))
                    if not result.get("sync_was_successful"):
                        error_msg = "sync_was_successful=False"
                    manifest.record_failure(video, srtin, srtout, error_msg)
                    logger.error("[%d/%d] %s: %s", idx, total, label, error_msg)
            except Exception as exc:
                manifest.record_failure(video, srtin, srtout, str(exc))
                logger.exception("[%d/%d] %s: exception", idx, total, label)

            # Save after every entry so a crash loses at most one entry.
            manifest.save()

    summary = manifest.summary()
    logger.info(
        "batch complete: %d succeeded, %d failed, %d skipped, %d pending",
        summary.get(STATUS_SUCCESS, 0),
        summary.get(STATUS_FAILED, 0),
        summary.get(STATUS_SKIPPED, 0),
        summary.get(STATUS_PENDING, 0),
    )
    retval = 1 if summary.get(STATUS_FAILED, 0) > 0 else 0
    return {"retval": retval, "summary": summary, "manifest_path": manifest_path}
