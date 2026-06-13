# -*- coding: utf-8 -*-
"""Resumable batch synchronization over a directory of episodes.

``run_batch`` walks a directory, finds each video's matching subtitle(s) (reusing
:func:`ffsubsync.ffsubsync._detect_srtin_from_reference`), and syncs each one by
delegating to :func:`ffsubsync.ffsubsync.run`. Progress is persisted to a JSON
*manifest* after every item, so a run that dies partway through can be re-invoked
and will resume: entries already marked ``synced`` (whose output still exists) are
skipped, while ``failed`` and not-yet-attempted entries are retried. ``--force``
ignores the manifest and re-syncs everything.
"""
import argparse
import copy
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from ffsubsync.constants import DEFAULT_MANIFEST_NAME, VIDEO_EXTENSIONS
from ffsubsync.ffsubsync import _detect_srtin_from_reference, run


logger: logging.Logger = logging.getLogger(__name__)

MANIFEST_VERSION: int = 1

# Per-entry status values recorded in the manifest.
STATUS_SYNCED: str = "synced"  # sync succeeded; output written
STATUS_FAILED: str = "failed"  # sync attempted but failed (retried next run)
STATUS_MISSING: str = "missing_subtitle"  # video has no input subtitle yet


@dataclass
class BatchItem:
    """One unit of batch work.

    ``reference``/``subtitle``/``output`` are absolute paths for use at runtime;
    ``key`` is the path relative to the batch directory and is the stable manifest
    key (so the manifest keeps working if the directory is moved or shared).
    """

    reference: str
    subtitle: Optional[str]
    output: Optional[str]
    key: str


def _is_video(path: str) -> bool:
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    return ext in VIDEO_EXTENSIONS


def _synced_output_for(subtitle: str) -> str:
    """`<stem>.synced.srt` next to *subtitle* (mirrors the auto-output naming in
    :func:`ffsubsync.ffsubsync._resolve_srtout`)."""
    return os.path.splitext(subtitle)[0] + ".synced.srt"


def enumerate_batch_items(batch_dir: str) -> List[BatchItem]:
    """Recursively find every (video, subtitle) sync to perform under *batch_dir*.

    Each video file (by :data:`ffsubsync.constants.VIDEO_EXTENSIONS`) contributes
    one item per matching subtitle. A video with no matching subtitle yet
    contributes a single ``subtitle=None`` item so it is recorded as
    ``missing_subtitle`` and re-checked on later runs (it becomes a real,
    sub-keyed item once a subtitle appears next to it). Our own ``*.synced.srt``
    outputs are never treated as inputs (excluded by
    :func:`_detect_srtin_from_reference`). Results are de-duplicated by key and
    returned in deterministic (sorted-key) order.
    """
    batch_dir = os.path.abspath(batch_dir)
    items: List[BatchItem] = []
    seen_keys = set()
    for root, dirs, files in os.walk(batch_dir):
        dirs.sort()  # deterministic recursion order
        for name in sorted(files):
            path = os.path.join(root, name)
            if not _is_video(path):
                continue
            subs = _detect_srtin_from_reference(path)
            if subs:
                for sub in subs:
                    key = os.path.relpath(sub, batch_dir)
                    if key in seen_keys:
                        # An unusual case: two videos sharing a stem (e.g.
                        # movie.mkv + movie.mp4) both match the same subtitle.
                        # Keep the first (deterministic) and skip duplicates.
                        continue
                    seen_keys.add(key)
                    items.append(
                        BatchItem(
                            reference=path,
                            subtitle=sub,
                            output=_synced_output_for(sub),
                            key=key,
                        )
                    )
            else:
                key = os.path.relpath(path, batch_dir)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                items.append(
                    BatchItem(reference=path, subtitle=None, output=None, key=key)
                )
    items.sort(key=lambda item: item.key)
    return items


def _empty_manifest() -> Dict[str, Any]:
    return {"version": MANIFEST_VERSION, "entries": {}}


def load_manifest(path: str) -> Dict[str, Any]:
    """Load the JSON manifest at *path*, or an empty manifest if absent.

    A manifest that cannot be parsed (corrupt/truncated JSON, e.g. from a crash
    mid-write before atomic saves were in place) is backed up to ``<path>.corrupt``
    and treated as empty rather than silently honored or lost.
    """
    if not os.path.exists(path):
        return _empty_manifest()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, OSError) as e:
        logger.warning("could not read manifest %s (%s); starting fresh", path, e)
        backup = path + ".corrupt"
        try:
            os.replace(path, backup)
            logger.warning("backed up unreadable manifest to %s", backup)
        except OSError:
            pass
        return _empty_manifest()
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("entries"), dict)
    ):
        logger.warning(
            "manifest %s has an unexpected structure; starting fresh", path
        )
        return _empty_manifest()
    data.setdefault("version", MANIFEST_VERSION)
    return data


def save_manifest(path: str, manifest: Dict[str, Any]) -> None:
    """Atomically write *manifest* to *path* (write temp + ``os.replace``) so an
    interrupted write can never corrupt previously-saved progress."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def _update_entry(
    manifest: Dict[str, Any],
    batch_dir: str,
    item: BatchItem,
    status: str,
    *,
    offset: Optional[float] = None,
    scale: Optional[float] = None,
    error: Optional[str] = None,
) -> None:
    manifest["entries"][item.key] = {
        "status": status,
        "reference": os.path.relpath(item.reference, batch_dir),
        "output": (
            os.path.relpath(item.output, batch_dir) if item.output else None
        ),
        "offset_seconds": offset,
        "framerate_scale_factor": scale,
        "error": error,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def should_skip(item: BatchItem, manifest: Dict[str, Any], force: bool) -> bool:
    """Whether *item* can be skipped on this run.

    Skip only a previously-``synced`` entry whose output file still exists on
    disk; ``--force`` never skips, missing-subtitle entries are always refreshed,
    and ``failed``/unknown entries are always retried.
    """
    if force:
        return False
    if item.subtitle is None:
        return False
    entry = manifest["entries"].get(item.key)
    if not entry or entry.get("status") != STATUS_SYNCED:
        return False
    return item.output is not None and os.path.exists(item.output)


def build_item_args(
    batch_args: argparse.Namespace, item: BatchItem
) -> argparse.Namespace:
    """A per-item args namespace for :func:`ffsubsync.ffsubsync.run`.

    Copies the batch args (so every per-file sync flag carries over) and pins the
    single reference/input/output for this item. An explicit ``srtout`` plus a
    single ``srtin`` with ``overwrite_input=False`` satisfies all ``validate_args``
    invariants without relying on auto-detection.
    """
    item_args = copy.copy(batch_args)
    item_args.reference = item.reference
    item_args.srtin = [item.subtitle]
    item_args.srtout = item.output
    item_args.overwrite_input = False
    item_args.auto_srtout = False
    item_args.batch = False  # guard against re-entering batch mode
    item_args.make_test_case = False  # never emit per-reference archives in batch
    item_args.serialize_speech = False
    item_args.extract_subs_from_stream = None
    return item_args


def validate_batch_args(args: argparse.Namespace) -> Optional[str]:
    """Return an error message if *args* are invalid for batch mode, else None."""
    if args.reference is None:
        return "batch mode requires a directory as the reference argument"
    if not os.path.isdir(args.reference):
        return "batch directory not found: {}".format(args.reference)
    conflicts = [
        ("-i/--srtin", bool(args.srtin)),
        ("-o/--srtout", args.srtout is not None),
        ("--overwrite-input", bool(args.overwrite_input)),
        ("--make-test-case", bool(args.make_test_case)),
        (
            "--extract-subs-from-stream",
            args.extract_subs_from_stream is not None,
        ),
    ]
    offending = [name for name, present in conflicts if present]
    if offending:
        return "cannot combine --batch with {}".format(", ".join(offending))
    return None


def run_batch(args: argparse.Namespace) -> int:
    """Sync every episode under ``args.reference``, resuming from the manifest.

    Returns a process exit code: ``2`` for invalid arguments, ``1`` if any item
    failed to sync during this run, otherwise ``0``. Missing-subtitle entries do
    not count as failures (they are expected/pending), so a run that only records
    missing subtitles still succeeds.
    """
    error = validate_batch_args(args)
    if error:
        logger.error(error)
        return 2
    batch_dir = os.path.abspath(args.reference)
    manifest_path = args.manifest or os.path.join(batch_dir, DEFAULT_MANIFEST_NAME)
    manifest = load_manifest(manifest_path)
    items = enumerate_batch_items(batch_dir)
    if not items:
        logger.warning("no video files found under %s", batch_dir)
    counts = {"synced": 0, "failed": 0, "skipped": 0, "missing": 0}
    for item in items:
        if should_skip(item, manifest, args.force):
            logger.info("skipping already-synced %s", item.key)
            counts["skipped"] += 1
            continue
        if item.subtitle is None:
            logger.info(
                "no subtitle found for %s; will retry on next run", item.key
            )
            _update_entry(
                manifest,
                batch_dir,
                item,
                STATUS_MISSING,
                error="no matching subtitle found",
            )
            counts["missing"] += 1
            save_manifest(manifest_path, manifest)
            continue
        logger.info(
            "syncing %s -> %s",
            item.key,
            os.path.relpath(item.output, batch_dir),
        )
        item_args = build_item_args(args, item)
        try:
            result = run(item_args)
        except Exception as e:  # one bad file must not abort the whole batch
            logger.exception("error syncing %s", item.key)
            _update_entry(
                manifest, batch_dir, item, STATUS_FAILED, error=str(e)
            )
            counts["failed"] += 1
            save_manifest(manifest_path, manifest)
            continue
        ok = bool(result.get("sync_was_successful")) and result.get("retval", 0) == 0
        if ok:
            _update_entry(
                manifest,
                batch_dir,
                item,
                STATUS_SYNCED,
                offset=result.get("offset_seconds"),
                scale=result.get("framerate_scale_factor"),
            )
            counts["synced"] += 1
        else:
            _update_entry(
                manifest, batch_dir, item, STATUS_FAILED, error="sync failed"
            )
            counts["failed"] += 1
        save_manifest(manifest_path, manifest)
    logger.info(
        "batch complete: %d synced, %d skipped, %d failed, %d missing subtitle(s)",
        counts["synced"],
        counts["skipped"],
        counts["failed"],
        counts["missing"],
    )
    return 1 if counts["failed"] else 0
