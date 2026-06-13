# -*- coding: utf-8 -*-
"""Tests for the --dry-run / --preview mode.

The preview path must *build* the ffmpeg/ffprobe commands it would run for every
reference-extraction route (audio VAD, remote --extract-audio-first, PGS, and
embedded-subtitle extraction) WITHOUT executing any of them, reading the video,
or downloading remote media. These tests mirror the mock style used in
``test_pgs.py`` / ``test_extract_audio.py``.
"""
import logging
import os
import shlex
from datetime import timedelta

import pytest

from ffsubsync.constants import DEFAULT_FRAME_RATE, SAMPLE_RATE
from ffsubsync.ffmpeg_utils import build_ffprobe_command, format_command
from ffsubsync.ffsubsync import (
    _run_impl,
    make_parser,
    run,
    run_preview,
)
from ffsubsync.speech_transformers import (
    PGSSpeechTransformer,
    VideoSpeechTransformer,
)

REMOTE_URL = "https://example.com/video.mp4"
LOCAL_REF = "/local/movie.mkv"


def _video(**overrides):
    kwargs = dict(
        vad="webrtc",
        sample_rate=SAMPLE_RATE,
        frame_rate=DEFAULT_FRAME_RATE,
        non_speech_label=0.0,
    )
    kwargs.update(overrides)
    return VideoSpeechTransformer(**kwargs)


def _by_label(commands, needle):
    """All argv lists whose label contains ``needle``."""
    return [argv for label, argv in commands if needle in label]


def _ban_execution(monkeypatch):
    """Make every subprocess / ffmpeg.probe entry point raise if invoked."""

    def boom(*args, **kwargs):
        raise AssertionError(
            "no subprocess/ffmpeg should run in dry-run (called with %r)" % (args,)
        )

    monkeypatch.setattr("ffsubsync.speech_transformers.subprocess.Popen", boom)
    monkeypatch.setattr("ffsubsync.speech_transformers.subprocess.call", boom)
    monkeypatch.setattr("ffsubsync.speech_transformers.ffmpeg.probe", boom)
    monkeypatch.setattr("ffsubsync.ffsubsync.subprocess.call", boom)


# --------------------------------------------------------------------------- #
# CLI wiring
# --------------------------------------------------------------------------- #
def test_cli_dry_run_and_preview_aliases():
    assert make_parser().parse_args(["movie.mkv", "--dry-run"]).dry_run is True
    assert make_parser().parse_args(["movie.mkv", "--preview"]).dry_run is True
    assert make_parser().parse_args(["movie.mkv"]).dry_run is False


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #
def test_build_ffprobe_command_basic():
    assert build_ffprobe_command("ffprobe", "movie.mkv") == [
        "ffprobe",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        "movie.mkv",
    ]


def test_build_ffprobe_command_sorts_kwargs_and_handles_none_value():
    # kwargs are emitted alphabetically; a None value yields a bare flag
    cmd = build_ffprobe_command(
        "ffprobe",
        "movie.mkv",
        show_packets=None,
        select_streams="s:0",
        show_entries="packet=pts_time,duration_time,size",
    )
    assert cmd == [
        "ffprobe",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        "-select_streams",
        "s:0",
        "-show_entries",
        "packet=pts_time,duration_time,size",
        "-show_packets",
        "movie.mkv",
    ]


def test_format_command_quotes_spaces_and_round_trips():
    rendered = format_command(["ffmpeg", "-i", "a b.mkv", "-"])
    assert rendered == "ffmpeg -i 'a b.mkv' -"
    assert shlex.split(rendered) == ["ffmpeg", "-i", "a b.mkv", "-"]


# --------------------------------------------------------------------------- #
# Path 1: normal audio reference
# --------------------------------------------------------------------------- #
def test_preview_audio_reference_webrtc():
    t = _video(vad="webrtc")
    commands = t.preview(LOCAL_REF)
    labels = [label for label, _ in commands]
    # no subtitle attempts when the VAD does not use embedded subs
    assert not any("embedded subtitles" in label for label in labels)
    # exactly a duration probe followed by the audio extraction
    assert _by_label(commands, "probe reference duration")[0] == build_ffprobe_command(
        t._ffprobe_cmd(), LOCAL_REF
    )
    extract = _by_label(commands, "extract audio for speech detection")[0]
    assert "s16le" in extract
    assert extract[extract.index("-i") + 1] == LOCAL_REF
    assert extract[-1] == "-"


# --------------------------------------------------------------------------- #
# Path 4 (as reference): embedded-subtitle extraction for subs_then_* VADs
# --------------------------------------------------------------------------- #
def test_preview_subs_then_webrtc_lists_embedded_attempts():
    commands = _video(vad="subs_then_webrtc").preview(LOCAL_REF)
    subs_cmds = _by_label(commands, "extract embedded subtitles")
    # first 5 streams are probed: 0:s:0 .. 0:s:4
    assert len(subs_cmds) == 5
    for i, argv in enumerate(subs_cmds):
        assert argv[argv.index("-map") + 1] == "0:s:%d" % i
        assert argv[-3:] == ["-f", "srt", "-"]
    # the audio fallback is still planned afterwards
    assert _by_label(
        commands, "extract audio for speech detection (vad=subs_then_webrtc)"
    )


def test_preview_embedded_subs_explicit_stream_only():
    commands = _video(vad="subs_then_webrtc", ref_stream="0:s:3").preview(LOCAL_REF)
    subs_cmds = _by_label(commands, "extract embedded subtitles")
    assert len(subs_cmds) == 1
    assert subs_cmds[0][subs_cmds[0].index("-map") + 1] == "0:s:3"


# --------------------------------------------------------------------------- #
# Path 2: remote --extract-audio-first
# --------------------------------------------------------------------------- #
def test_preview_extract_audio_first_remote():
    t = _video(
        vad="webrtc",
        extract_audio_first=True,
        start_seconds=30,
        max_duration_seconds=600,
    )
    commands = t.preview(REMOTE_URL)

    copy = _by_label(commands, "copy remote audio")[0]
    assert "-vn" in copy
    assert copy[copy.index("-acodec") + 1] == "copy"
    assert copy[copy.index("-i") + 1] == REMOTE_URL
    # extract t=0..(start+max) so the later seek to --start-seconds stays accurate
    assert copy[copy.index("-t") + 1] == str(timedelta(seconds=630))

    placeholder = copy[-1]
    assert placeholder.endswith("ffsubsync-extracted-audio.mka")
    # preview only builds the path; it must never create the file
    assert not os.path.exists(placeholder)

    # downstream commands operate on the local placeholder, not the remote URL
    probe = _by_label(commands, "probe reference duration")[0]
    assert probe[-1] == placeholder
    extract = _by_label(commands, "extract audio for speech detection")[0]
    assert extract[extract.index("-i") + 1] == placeholder


# --------------------------------------------------------------------------- #
# Path 3: PGS reference
# --------------------------------------------------------------------------- #
def test_preview_pgs_explicit_stream():
    commands = PGSSpeechTransformer(
        sample_rate=SAMPLE_RATE, ref_stream="0:s:2"
    ).preview(LOCAL_REF)
    assert len(commands) == 1
    label, argv = commands[0]
    assert "PGS packet timings" in label
    # the "0:" input-index prefix is stripped for ffprobe -select_streams
    assert argv[argv.index("-select_streams") + 1] == "s:2"
    assert "-show_packets" in argv


def test_preview_pgs_stream_without_prefix_normalized():
    commands = PGSSpeechTransformer(
        sample_rate=SAMPLE_RATE, ref_stream="s:1"
    ).preview(LOCAL_REF)
    _, argv = commands[0]
    assert argv[argv.index("-select_streams") + 1] == "s:1"


def test_preview_pgs_auto_detect():
    commands = PGSSpeechTransformer(
        sample_rate=SAMPLE_RATE, ref_stream=None
    ).preview(LOCAL_REF)
    assert len(commands) == 2
    auto_label, auto_argv = commands[0]
    assert "auto-detect the PGS subtitle track" in auto_label
    # auto-detect is a plain show_streams probe (no -select_streams yet)
    assert "-select_streams" not in auto_argv
    assert auto_argv == [
        auto_argv[0],
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        LOCAL_REF,
    ]
    # the timings probe shows a placeholder since the stream is unknown until detected
    timings_argv = commands[1][1]
    assert timings_argv[timings_argv.index("-select_streams") + 1] == "s:<detected>"


# --------------------------------------------------------------------------- #
# run_preview orchestration
# --------------------------------------------------------------------------- #
def test_run_preview_extract_subs_command(caplog):
    args = make_parser().parse_args(
        ["movie.mkv", "--extract-subs-from-stream", "0", "-o", "out.srt"]
    )
    result = {}
    with caplog.at_level(logging.INFO):
        synced = run_preview(args, result)
    assert synced is False
    cmds = result["dry_run_commands"]
    assert len(cmds) == 1
    assert "-map 0:s:0" in cmds[0]
    assert "-f srt" in cmds[0]
    assert cmds[0].endswith("out.srt")
    assert any("[dry-run]" in rec.getMessage() for rec in caplog.records)


def test_run_preview_no_reference():
    args = make_parser().parse_args([])
    result = {}
    assert run_preview(args, result) is False
    assert result["dry_run_commands"] == []


def test_run_preview_subtitle_reference_needs_no_commands(monkeypatch):
    # a subtitle / numpy reference has no "speech_extract" step -> no ffmpeg work
    class _FakePipe:
        named_steps = {}

    monkeypatch.setattr(
        "ffsubsync.ffsubsync.make_reference_pipe", lambda a, **k: _FakePipe()
    )
    args = make_parser().parse_args(["ref.srt"])
    result = {}
    assert run_preview(args, result) is False
    assert result["dry_run_commands"] == []


# --------------------------------------------------------------------------- #
# Core guarantee: preview never executes anything
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "argv",
    [
        [LOCAL_REF],  # audio path (default subs_then_webrtc VAD)
        [REMOTE_URL, "--vad", "webrtc", "--extract-audio-first"],  # extract-audio-first
        [LOCAL_REF, "--pgs-ref-stream"],  # PGS auto-detect
        [LOCAL_REF, "--pgs-ref-stream", "0:s:2"],  # PGS explicit
        [LOCAL_REF, "--extract-subs-from-stream", "0", "-o", "out.srt"],  # extract subs
    ],
)
def test_run_preview_never_executes(monkeypatch, argv):
    _ban_execution(monkeypatch)
    args = make_parser().parse_args(argv)
    result = {}
    assert run_preview(args, result) is False
    # commands were produced for every path, yet nothing was run
    assert result["dry_run_commands"]


# --------------------------------------------------------------------------- #
# End-to-end through run(): dry-run exits cleanly without executing
# --------------------------------------------------------------------------- #
def test_run_end_to_end_dry_run(monkeypatch, tmp_path):
    _ban_execution(monkeypatch)
    mkv = tmp_path / "movie.mkv"
    mkv.write_bytes(b"\x00" * 16)
    srt = tmp_path / "in.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nhello\n")

    args = make_parser().parse_args(
        [str(mkv), "-i", str(srt), "--vad", "webrtc", "--dry-run"]
    )
    result = run(args)
    assert result["retval"] == 0
    assert result["sync_was_successful"] is False
    assert result["dry_run_commands"]


# --------------------------------------------------------------------------- #
# Regression: the normal (non-dry-run) path must NOT route to preview
# --------------------------------------------------------------------------- #
def test_non_dry_run_does_not_invoke_preview(monkeypatch):
    def fail_preview(*args, **kwargs):
        raise AssertionError("run_preview must not run when dry_run is False")

    monkeypatch.setattr("ffsubsync.ffsubsync.run_preview", fail_preview)
    monkeypatch.setattr(
        "ffsubsync.ffsubsync.extract_subtitles_from_reference", lambda a: 0
    )
    args = make_parser().parse_args(
        ["movie.mkv", "--extract-subs-from-stream", "0", "-o", "out.srt"]
    )
    assert args.dry_run is False
    result = {}
    assert _run_impl(args, result) is True
    assert result["retval"] == 0
