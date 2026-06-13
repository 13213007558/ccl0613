# -*- coding: utf-8 -*-
import os

import pytest

from ffsubsync.batch import (
    enumerate_batch_items,
    load_manifest,
    run_batch,
    save_manifest,
)
from ffsubsync.ffsubsync import make_parser


def _touch(*paths):
    for path in paths:
        open(str(path), "w").close()


def _batch_args(batch_dir, **overrides):
    """Parsed CLI args for ``ffs <batch_dir> --batch`` plus attribute overrides."""
    args = make_parser().parse_args([str(batch_dir), "--batch"])
    for key, value in overrides.items():
        setattr(args, key, value)
    return args


def make_fake_run(calls, fail_basenames=()):
    """A stand-in for ffsubsync.ffsubsync.run that needs no ffmpeg/video.

    Records each invocation's input path in *calls*. For inputs whose basename is
    in *fail_basenames* it reports a failed sync (and writes no output, matching
    the real behavior); otherwise it writes the output file and reports success.
    """
    fail = set(fail_basenames)

    def fake_run(args):
        srtin = args.srtin[0]
        calls.append(srtin)
        if os.path.basename(srtin) in fail:
            return {
                "retval": 0,
                "sync_was_successful": False,
                "offset_seconds": None,
                "framerate_scale_factor": None,
            }
        with open(args.srtout, "w", encoding="utf-8") as f:
            f.write("1\n00:00:01,000 --> 00:00:02,000\nhi\n")
        return {
            "retval": 0,
            "sync_was_successful": True,
            "offset_seconds": 1.5,
            "framerate_scale_factor": 1.0,
        }

    return fake_run


def _manifest_path(batch_dir):
    return str(batch_dir / ".ffsubsync-manifest.json")


# --------------------------------------------------------------------------- #
# enumeration
# --------------------------------------------------------------------------- #
def test_enumerate_matches_subs_and_records_missing(tmp_path):
    d = tmp_path / "season"
    d.mkdir()
    _touch(
        d / "ep1.mkv",
        d / "ep1.srt",  # matches ep1
        d / "ep2.mkv",
        d / "ep2.en.srt",  # matches ep2 (language suffix)
        d / "ep2.synced.srt",  # our own output: must NOT be picked up as input
        d / "ep3.mkv",  # no subtitle -> missing entry
    )
    by_key = {it.key: it for it in enumerate_batch_items(str(d))}
    assert set(by_key) == {"ep1.srt", "ep2.en.srt", "ep3.mkv"}
    assert by_key["ep1.srt"].output.endswith("ep1.synced.srt")
    assert by_key["ep2.en.srt"].output.endswith("ep2.en.synced.srt")
    assert by_key["ep3.mkv"].subtitle is None
    assert by_key["ep3.mkv"].output is None


def test_enumerate_recurses_subfolders(tmp_path):
    d = tmp_path / "show"
    s1 = d / "Season 01"
    s2 = d / "Season 02"
    s1.mkdir(parents=True)
    s2.mkdir(parents=True)
    _touch(s1 / "e1.mkv", s1 / "e1.srt", s2 / "e2.mkv", s2 / "e2.srt")
    keys = {it.key for it in enumerate_batch_items(str(d))}
    assert keys == {
        os.path.join("Season 01", "e1.srt"),
        os.path.join("Season 02", "e2.srt"),
    }


def test_enumerate_ignores_non_video_files(tmp_path):
    d = tmp_path / "season"
    d.mkdir()
    _touch(d / "notes.txt", d / "orphan.srt", d / "poster.jpg")
    assert enumerate_batch_items(str(d)) == []


# --------------------------------------------------------------------------- #
# manifest persistence
# --------------------------------------------------------------------------- #
def test_manifest_round_trip_and_atomic_write(tmp_path):
    path = str(tmp_path / "m.json")
    assert load_manifest(path) == {"version": 1, "entries": {}}  # absent -> empty
    manifest = {"version": 1, "entries": {"a.srt": {"status": "synced"}}}
    save_manifest(path, manifest)
    assert load_manifest(path) == manifest
    assert not os.path.exists(path + ".tmp")  # temp file cleaned up by os.replace


def test_load_corrupt_manifest_backs_up_and_resets(tmp_path):
    path = tmp_path / "m.json"
    path.write_text("{ this is not valid json", encoding="utf-8")
    assert load_manifest(str(path)) == {"version": 1, "entries": {}}
    assert (tmp_path / "m.json.corrupt").exists()  # backed up, not lost
    assert not path.exists()  # moved aside


# --------------------------------------------------------------------------- #
# run_batch: first run, resume, force
# --------------------------------------------------------------------------- #
def test_first_run_processes_all_and_writes_manifest(tmp_path, monkeypatch):
    d = tmp_path / "season"
    d.mkdir()
    _touch(d / "e1.mkv", d / "e1.srt", d / "e2.mkv", d / "e2.srt")
    calls = []
    monkeypatch.setattr("ffsubsync.batch.run", make_fake_run(calls))

    assert run_batch(_batch_args(d)) == 0
    assert sorted(os.path.basename(c) for c in calls) == ["e1.srt", "e2.srt"]
    assert (d / "e1.synced.srt").exists()
    assert (d / "e2.synced.srt").exists()

    entries = load_manifest(_manifest_path(d))["entries"]
    assert entries["e1.srt"]["status"] == "synced"
    assert entries["e1.srt"]["offset_seconds"] == 1.5
    assert entries["e1.srt"]["framerate_scale_factor"] == 1.0
    assert entries["e1.srt"]["output"] == "e1.synced.srt"


def test_resume_skips_synced_retries_failed(tmp_path, monkeypatch):
    d = tmp_path / "season"
    d.mkdir()
    _touch(d / "good.mkv", d / "good.srt", d / "bad.mkv", d / "bad.srt")

    # First run: bad.srt fails, good.srt succeeds.
    monkeypatch.setattr(
        "ffsubsync.batch.run", make_fake_run([], fail_basenames=["bad.srt"])
    )
    assert run_batch(_batch_args(d)) == 1  # one failure -> nonzero exit
    entries = load_manifest(_manifest_path(d))["entries"]
    assert entries["good.srt"]["status"] == "synced"
    assert entries["bad.srt"]["status"] == "failed"

    # Second run: everything succeeds; the already-synced good.srt is skipped and
    # only the previously-failed bad.srt is retried.
    calls = []
    monkeypatch.setattr("ffsubsync.batch.run", make_fake_run(calls))
    assert run_batch(_batch_args(d)) == 0
    assert [os.path.basename(c) for c in calls] == ["bad.srt"]
    assert load_manifest(_manifest_path(d))["entries"]["bad.srt"]["status"] == "synced"


def test_resync_when_output_deleted(tmp_path, monkeypatch):
    d = tmp_path / "season"
    d.mkdir()
    _touch(d / "e1.mkv", d / "e1.srt")
    monkeypatch.setattr("ffsubsync.batch.run", make_fake_run([]))
    run_batch(_batch_args(d))
    out = d / "e1.synced.srt"
    assert out.exists()

    # Delete the output: even though the manifest says synced, it must re-sync.
    out.unlink()
    calls = []
    monkeypatch.setattr("ffsubsync.batch.run", make_fake_run(calls))
    run_batch(_batch_args(d))
    assert [os.path.basename(c) for c in calls] == ["e1.srt"]
    assert out.exists()


def test_missing_then_added_subtitle_is_synced(tmp_path, monkeypatch):
    d = tmp_path / "season"
    d.mkdir()
    _touch(d / "e1.mkv")  # no subtitle yet
    calls = []
    monkeypatch.setattr("ffsubsync.batch.run", make_fake_run(calls))

    assert run_batch(_batch_args(d)) == 0  # missing subtitle is not a failure
    assert calls == []  # nothing to sync
    assert (
        load_manifest(_manifest_path(d))["entries"]["e1.mkv"]["status"]
        == "missing_subtitle"
    )

    # The subtitle arrives later; a re-run now syncs it.
    _touch(d / "e1.srt")
    run_batch(_batch_args(d))
    assert [os.path.basename(c) for c in calls] == ["e1.srt"]
    assert load_manifest(_manifest_path(d))["entries"]["e1.srt"]["status"] == "synced"


def test_force_reprocesses_everything(tmp_path, monkeypatch):
    d = tmp_path / "season"
    d.mkdir()
    _touch(d / "e1.mkv", d / "e1.srt", d / "e2.mkv", d / "e2.srt")
    monkeypatch.setattr("ffsubsync.batch.run", make_fake_run([]))
    run_batch(_batch_args(d))  # all synced, outputs present

    calls = []
    monkeypatch.setattr("ffsubsync.batch.run", make_fake_run(calls))
    assert run_batch(_batch_args(d, force=True)) == 0
    assert sorted(os.path.basename(c) for c in calls) == ["e1.srt", "e2.srt"]


def test_custom_manifest_path(tmp_path, monkeypatch):
    d = tmp_path / "season"
    d.mkdir()
    _touch(d / "e1.mkv", d / "e1.srt")
    custom = tmp_path / "custom.json"
    monkeypatch.setattr("ffsubsync.batch.run", make_fake_run([]))
    run_batch(_batch_args(d, manifest=str(custom)))
    assert custom.exists()
    assert not (d / ".ffsubsync-manifest.json").exists()


# --------------------------------------------------------------------------- #
# exit codes and argument validation
# --------------------------------------------------------------------------- #
def test_only_missing_subtitle_is_success(tmp_path, monkeypatch):
    d = tmp_path / "season"
    d.mkdir()
    _touch(d / "e1.mkv")  # missing subtitle only
    monkeypatch.setattr("ffsubsync.batch.run", make_fake_run([]))
    assert run_batch(_batch_args(d)) == 0


def test_missing_directory_rejected(tmp_path):
    assert run_batch(_batch_args(tmp_path / "does-not-exist")) == 2


@pytest.mark.parametrize(
    "override",
    [
        {"overwrite_input": True},
        {"srtout": "out.srt"},
        {"make_test_case": True},
        {"srtin": ["in.srt"]},
        {"extract_subs_from_stream": "0:s:0"},
    ],
)
def test_conflicting_flags_rejected(tmp_path, monkeypatch, override):
    d = tmp_path / "season"
    d.mkdir()
    _touch(d / "e1.mkv", d / "e1.srt")
    calls = []
    monkeypatch.setattr("ffsubsync.batch.run", make_fake_run(calls))
    assert run_batch(_batch_args(d, **override)) == 2
    assert calls == []  # never attempted a sync
    assert not (d / ".ffsubsync-manifest.json").exists()  # no manifest written
