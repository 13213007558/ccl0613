# -*- coding: utf-8 -*-
"""Tests for the ``--json-report`` machine-readable sync report.

The interesting scenario (and the one the feature primarily targets) is batch
syncing: several same-named subtitles auto-detected from a single reference.
These tests drive the real ``run()`` end-to-end without ffmpeg by using an
``.srt`` reference (a pure-Python speech pipeline) together with ``--skip-sync``,
so each input takes the normal per-file code path while alignment is short-
circuited to a deterministic offset/framerate.
"""
import json
import os

import pytest

from ffsubsync import ffsubsync
from ffsubsync.ffsubsync import _maybe_write_json_report, make_parser, run


# A few real cues so the subtitle parser yields a non-empty speech pipeline.
SRT = (
    "1\n00:00:01,000 --> 00:00:02,000\nHello\n\n"
    "2\n00:00:03,000 --> 00:00:04,000\nWorld\n\n"
    "3\n00:00:05,000 --> 00:00:06,000\nFoo bar baz\n\n"
)

# Flags that make a sync deterministic and ffmpeg-free for an .srt reference.
SKIP_FLAGS = ["--skip-sync", "--skip-infer-framerate-ratio", "--no-fix-framerate"]


def _write(path, content=SRT):
    with open(str(path), "w", encoding="utf-8") as f:
        f.write(content)


def _media(tmp_path, *names):
    """Create a media dir containing ``names`` (each filled with valid srt)."""
    d = tmp_path / "media"
    d.mkdir()
    for name in names:
        _write(d / name)
    return d


def _parse(reference, *extra):
    return make_parser().parse_args([str(reference), *extra])


# --------------------------------------------------------------------------- #
# The writer helper in isolation.
# --------------------------------------------------------------------------- #
def test_writer_serializes_overall_flag_and_per_file_entries(tmp_path):
    report_path = tmp_path / "report.json"
    args = make_parser().parse_args(["ref.mkv"])
    args.json_report = str(report_path)
    result = {
        "retval": 0,
        "sync_was_successful": False,
        "offset_seconds": 1.5,
        "framerate_scale_factor": 1.0,
        "sync_results": [
            {
                "input": "a.srt",
                "output": "a.synced.srt",
                "sync_was_successful": True,
                "offset_seconds": 1.5,
                "framerate_scale_factor": 1.0,
                "error": None,
            },
            {
                "input": "b.srt",
                "output": "b.synced.srt",
                "sync_was_successful": False,
                "offset_seconds": None,
                "framerate_scale_factor": None,
                "error": "boom",
            },
        ],
    }
    _maybe_write_json_report(args, result)

    with open(str(report_path), encoding="utf-8") as f:
        data = json.load(f)
    # overall flag is false because not every file succeeded
    assert data["sync_was_successful"] is False
    # the report's results are exactly the per-file breakdown
    assert data["results"] == result["sync_results"]
    assert {r["input"] for r in data["results"]} == {"a.srt", "b.srt"}
    failed = next(r for r in data["results"] if r["input"] == "b.srt")
    assert failed["error"] == "boom"
    assert failed["offset_seconds"] is None


def test_writer_is_noop_without_flag(tmp_path):
    args = make_parser().parse_args(["ref.mkv"])
    assert args.json_report is None
    # no flag -> writes nothing, raises nothing, creates no files
    _maybe_write_json_report(
        args, {"retval": 0, "sync_was_successful": True, "sync_results": []}
    )
    assert list(tmp_path.iterdir()) == []


def test_writer_reports_write_failure_via_retval(tmp_path):
    # point the report at a path whose parent does not exist
    bad_path = tmp_path / "missing_dir" / "report.json"
    args = make_parser().parse_args(["ref.mkv"])
    args.json_report = str(bad_path)
    result = {"retval": 0, "sync_was_successful": True, "sync_results": []}
    _maybe_write_json_report(args, result)
    # the failure to write the requested report is surfaced, not swallowed
    assert result["retval"] == 1
    assert not bad_path.exists()


# --------------------------------------------------------------------------- #
# End-to-end through run(): the auto-detected-multiple-subtitles scenario.
# --------------------------------------------------------------------------- #
def test_report_for_autodetected_multiple_subtitles(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    d = _media(tmp_path, "movie.srt", "movie.en.srt", "movie.es.srt")
    report_path = tmp_path / "report.json"
    # only the reference is passed; the two siblings are auto-detected
    args = _parse(d / "movie.srt", "--json-report", str(report_path), *SKIP_FLAGS)

    res = run(args)

    # old/back-compat fields on the result are still present...
    assert res["retval"] == 0
    assert res["sync_was_successful"] is True
    assert res["offset_seconds"] == 0.0
    assert res["framerate_scale_factor"] == 1.0
    # ...and the new per-file breakdown has one entry per detected input
    assert {os.path.basename(r["input"]) for r in res["sync_results"]} == {
        "movie.en.srt",
        "movie.es.srt",
    }

    with open(str(report_path), encoding="utf-8") as f:
        data = json.load(f)
    assert data["sync_was_successful"] is True
    by_input = {os.path.basename(r["input"]): r for r in data["results"]}
    assert set(by_input) == {"movie.en.srt", "movie.es.srt"}
    for name, entry in by_input.items():
        assert entry["sync_was_successful"] is True
        assert entry["error"] is None
        assert entry["offset_seconds"] == 0.0
        assert entry["framerate_scale_factor"] == 1.0
        # output is written next to each input as <name>.synced.srt
        assert os.path.basename(entry["output"]) == name.replace(
            ".srt", ".synced.srt"
        )


def test_report_records_per_file_failure_reason(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    d = _media(tmp_path, "movie.srt", "movie.en.srt", "movie.es.srt")
    report_path = tmp_path / "report.json"

    # make exactly one of the detected inputs fail during sync setup
    real_maker = ffsubsync.get_srt_pipe_maker

    def flaky_maker(args, srtin):
        if srtin is not None and srtin.endswith("movie.es.srt"):
            raise RuntimeError("boom on es")
        return real_maker(args, srtin)

    monkeypatch.setattr(ffsubsync, "get_srt_pipe_maker", flaky_maker)

    args = _parse(d / "movie.srt", "--json-report", str(report_path), *SKIP_FLAGS)
    res = run(args)

    # one input failed, so the overall run is not successful
    assert res["sync_was_successful"] is False

    by_input = {os.path.basename(r["input"]): r for r in res["sync_results"]}
    good, bad = by_input["movie.en.srt"], by_input["movie.es.srt"]
    assert good["sync_was_successful"] is True
    assert good["error"] is None
    assert bad["sync_was_successful"] is False
    assert "boom on es" in bad["error"]
    # the intended output path is still recorded for the failed file
    assert os.path.basename(bad["output"]) == "movie.es.synced.srt"

    with open(str(report_path), encoding="utf-8") as f:
        data = json.load(f)
    assert data["sync_was_successful"] is False
    assert len(data["results"]) == 2


def test_default_behavior_unchanged_without_flag(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    d = _media(tmp_path, "movie.srt", "movie.en.srt")
    args = _parse(d / "movie.srt", *SKIP_FLAGS)

    res = run(args)

    # the legacy result contract is intact
    assert res["retval"] == 0
    for key in ("retval", "offset_seconds", "framerate_scale_factor", "sync_was_successful"):
        assert key in res
    # and no report file is produced when the flag is absent
    assert not any(p.suffix == ".json" for p in d.iterdir())
