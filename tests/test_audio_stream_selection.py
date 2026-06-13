# -*- coding: utf-8 -*-
"""Tests for --list-audio-streams, --audio-language, --audio-title."""
import argparse
from io import StringIO
from unittest.mock import patch

import pytest

from ffsubsync.speech_transformers import (
    AudioStreamInfo,
    probe_audio_streams,
    format_audio_streams_table,
    resolve_audio_stream,
)


# ---------------------------------------------------------------------------
# Mock ffprobe data
# ---------------------------------------------------------------------------


def _mkprobe(streams, duration="120.0"):
    """Build a minimal ffprobe result dict."""
    return {
        "format": {"duration": duration},
        "streams": streams,
    }


def _audio_stream(
    index,
    codec="aac",
    channels=2,
    language=None,
    title=None,
    default=False,
):
    tags = {}
    if language is not None:
        tags["language"] = language
    if title is not None:
        tags["title"] = title
    return {
        "index": index,
        "codec_type": "audio",
        "codec_name": codec,
        "channels": channels,
        "tags": tags,
        "disposition": {"default": 1 if default else 0},
    }


def _video_stream(index):
    return {"index": index, "codec_type": "video", "codec_name": "h264"}


def _subtitle_stream(index, codec="subrip", language=None):
    tags = {}
    if language is not None:
        tags["language"] = language
    return {
        "index": index,
        "codec_type": "subtitle",
        "codec_name": codec,
        "tags": tags,
    }


# Typical multilingual Blu-ray rip: 4 audio tracks + 2 subtitle tracks.
SAMPLE_STREAMS = [
    _video_stream(0),
    _audio_stream(1, codec="dts", channels=6, language="jpn", title="", default=True),
    _audio_stream(2, codec="aac", channels=2, language="eng", title="English Dub"),
    _audio_stream(3, codec="aac", channels=2, language="chi", title="Mandarin Dub"),
    _audio_stream(
        4, codec="aac", channels=2, language="eng", title="Director Commentary"
    ),
    _subtitle_stream(5, language="eng"),
    _subtitle_stream(6, language="chi"),
]


# ---------------------------------------------------------------------------
# probe_audio_streams
# ---------------------------------------------------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_probe_enumerates_audio_only(mock_probe, mock_bin):
    mock_probe.return_value = _mkprobe(SAMPLE_STREAMS)
    streams = probe_audio_streams("movie.mkv")

    assert len(streams) == 4
    assert streams[0].ffmpeg_stream_spec == "0:a:0"
    assert streams[1].ffmpeg_stream_spec == "0:a:1"
    assert streams[2].ffmpeg_stream_spec == "0:a:2"
    assert streams[3].ffmpeg_stream_spec == "0:a:3"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_probe_metadata(mock_probe, mock_bin):
    mock_probe.return_value = _mkprobe(SAMPLE_STREAMS)
    streams = probe_audio_streams("movie.mkv")

    assert streams[0].codec_name == "dts"
    assert streams[0].channels == 6
    assert streams[0].language == "jpn"
    assert streams[0].default_audio is True

    assert streams[1].language == "eng"
    assert streams[1].title == "English Dub"
    assert streams[1].default_audio is False

    assert streams[3].title == "Director Commentary"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_probe_empty_when_no_audio(mock_probe, mock_bin):
    mock_probe.return_value = _mkprobe([_video_stream(0), _subtitle_stream(1)])
    assert probe_audio_streams("video.mkv") == []


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_probe_returns_empty_on_ffprobe_failure(mock_probe, mock_bin):
    mock_probe.side_effect = RuntimeError("ffprobe not found")
    assert probe_audio_streams("video.mkv") == []


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_probe_handles_missing_tags(mock_probe, mock_bin):
    """Streams with no tags or disposition dicts should not crash."""
    mock_probe.return_value = _mkprobe(
        [{"index": 0, "codec_type": "audio", "codec_name": "pcm", "channels": 1}]
    )
    streams = probe_audio_streams("audio.wav")
    assert len(streams) == 1
    assert streams[0].language is None
    assert streams[0].title is None
    assert streams[0].default_audio is False


# ---------------------------------------------------------------------------
# resolve_audio_stream
# ---------------------------------------------------------------------------


def _probed():
    """Return probed AudioStreamInfo list from SAMPLE_STREAMS (sync helper)."""
    return [
        AudioStreamInfo("0:a:0", 1, "dts", 6, "jpn", "", True),
        AudioStreamInfo("0:a:1", 2, "aac", 2, "eng", "English Dub", False),
        AudioStreamInfo("0:a:2", 3, "aac", 2, "chi", "Mandarin Dub", False),
        AudioStreamInfo("0:a:3", 4, "aac", 2, "eng", "Director Commentary", False),
    ]


def test_resolve_by_language():
    assert resolve_audio_stream(_probed(), language="eng") == "0:a:1"


def test_resolve_by_language_case_insensitive():
    assert resolve_audio_stream(_probed(), language="ENG") == "0:a:1"


def test_resolve_by_title_substring():
    assert resolve_audio_stream(_probed(), title="commentary") == "0:a:3"


def test_resolve_by_title_case_insensitive():
    assert resolve_audio_stream(_probed(), title="MANDARIN") == "0:a:2"


def test_resolve_language_and_title():
    """Both must match."""
    assert (
        resolve_audio_stream(_probed(), language="eng", title="commentary") == "0:a:3"
    )


def test_resolve_language_and_title_no_match():
    """Language matches but title doesn't -> None."""
    assert (
        resolve_audio_stream(_probed(), language="eng", title="mandarin") is None
    )


def test_resolve_first_match_wins():
    """Two eng streams; first one in container order wins."""
    assert resolve_audio_stream(_probed(), language="eng") == "0:a:1"


def test_resolve_no_match():
    assert resolve_audio_stream(_probed(), language="fra") is None


def test_resolve_empty_list():
    assert resolve_audio_stream([], language="eng") is None


def test_resolve_none_filters():
    """No filters at all -> first stream."""
    assert resolve_audio_stream(_probed()) == "0:a:0"


# ---------------------------------------------------------------------------
# format_audio_streams_table
# ---------------------------------------------------------------------------


def test_format_table_header():
    table = format_audio_streams_table(_probed())
    lines = table.splitlines()
    assert "Index" in lines[0]
    assert "Spec" in lines[0]
    assert "Language" in lines[0] or "Title" in lines[0]


def test_format_table_rows():
    table = format_audio_streams_table(_probed())
    assert "0:a:0" in table
    assert "jpn" in table
    assert "English Dub" in table
    assert "yes" in table  # default flag on first stream


def test_format_table_empty():
    assert "No audio streams" in format_audio_streams_table([])


# ---------------------------------------------------------------------------
# CLI wiring: --list-audio-streams
# ---------------------------------------------------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_list_audio_streams_prints_and_exits(mock_probe, mock_bin, capsys):
    """--list-audio-streams should print table and return without syncing."""
    from ffsubsync.ffsubsync import _run_impl

    mock_probe.return_value = _mkprobe(SAMPLE_STREAMS)
    args = argparse.Namespace(
        reference="movie.mkv",
        list_audio_streams=True,
        extract_subs_from_stream=None,
        ffmpeg_path=None,
        gui_mode=False,
        srtin=None,
        srtout=None,
        make_test_case=False,
        serialize_speech=False,
        merge_with_reference=False,
        reference_stream=None,
        audio_language=None,
        audio_title=None,
    )
    result = {"retval": -1}
    done = _run_impl(args, result)
    assert done is True
    assert result["retval"] == 0
    captured = capsys.readouterr()
    assert "0:a:0" in captured.out
    assert "jpn" in captured.out


def test_list_audio_streams_requires_reference():
    from ffsubsync.ffsubsync import _run_impl

    args = argparse.Namespace(
        reference=None,
        list_audio_streams=True,
        extract_subs_from_stream=None,
        ffmpeg_path=None,
        gui_mode=False,
    )
    result = {"retval": -1}
    done = _run_impl(args, result)
    assert done is True
    assert result["retval"] == 1


# ---------------------------------------------------------------------------
# CLI wiring: --audio-language / --audio-title resolution in make_reference_pipe
# ---------------------------------------------------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_audio_language_overrides_ref_stream(mock_probe, mock_bin):
    """--audio-language should resolve to a concrete 0:a:N ref_stream."""
    from ffsubsync.ffsubsync import make_reference_pipe

    mock_probe.return_value = _mkprobe(SAMPLE_STREAMS)
    args = argparse.Namespace(
        reference="movie.mkv",
        reference_stream=None,
        audio_language="chi",
        audio_title=None,
        multi_segment_sync=False,
        vad=None,
        frame_rate=100,
        non_speech_label=0,
        start_seconds=0,
        ffmpeg_path=None,
        vlc_mode=False,
        gui_mode=False,
        max_duration_seconds=None,
        extract_audio_first=False,
        reference_encoding=None,
    )
    pipe = make_reference_pipe(args)
    # The pipeline's speech_extract step should have ref_stream = "0:a:2"
    st = pipe.named_steps["speech_extract"]
    assert st.ref_stream == "0:a:2"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_explicit_audio_ref_stream_not_overridden(mock_probe, mock_bin):
    """--reference-stream 0:a:1 must win over --audio-language."""
    from ffsubsync.ffsubsync import make_reference_pipe

    mock_probe.return_value = _mkprobe(SAMPLE_STREAMS)
    args = argparse.Namespace(
        reference="movie.mkv",
        reference_stream="0:a:1",
        audio_language="chi",
        audio_title=None,
        multi_segment_sync=False,
        vad=None,
        frame_rate=100,
        non_speech_label=0,
        start_seconds=0,
        ffmpeg_path=None,
        vlc_mode=False,
        gui_mode=False,
        max_duration_seconds=None,
        extract_audio_first=False,
        reference_encoding=None,
    )
    pipe = make_reference_pipe(args)
    st = pipe.named_steps["speech_extract"]
    assert st.ref_stream == "0:a:1"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_audio_title_resolution(mock_probe, mock_bin):
    """--audio-title 'commentary' should resolve to the commentary track."""
    from ffsubsync.ffsubsync import make_reference_pipe

    mock_probe.return_value = _mkprobe(SAMPLE_STREAMS)
    args = argparse.Namespace(
        reference="movie.mkv",
        reference_stream=None,
        audio_language=None,
        audio_title="commentary",
        multi_segment_sync=False,
        vad=None,
        frame_rate=100,
        non_speech_label=0,
        start_seconds=0,
        ffmpeg_path=None,
        vlc_mode=False,
        gui_mode=False,
        max_duration_seconds=None,
        extract_audio_first=False,
        reference_encoding=None,
    )
    pipe = make_reference_pipe(args)
    st = pipe.named_steps["speech_extract"]
    assert st.ref_stream == "0:a:3"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_no_audio_flags_leaves_ref_stream_none(mock_probe, mock_bin):
    """Without --audio-language/--audio-title, ref_stream stays None."""
    from ffsubsync.ffsubsync import make_reference_pipe

    mock_probe.return_value = _mkprobe(SAMPLE_STREAMS)
    args = argparse.Namespace(
        reference="movie.mkv",
        reference_stream=None,
        audio_language=None,
        audio_title=None,
        multi_segment_sync=False,
        vad=None,
        frame_rate=100,
        non_speech_label=0,
        start_seconds=0,
        ffmpeg_path=None,
        vlc_mode=False,
        gui_mode=False,
        max_duration_seconds=None,
        extract_audio_first=False,
        reference_encoding=None,
    )
    pipe = make_reference_pipe(args)
    st = pipe.named_steps["speech_extract"]
    assert st.ref_stream is None


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_subtitle_ref_stream_not_overridden_by_audio_lang(mock_probe, mock_bin):
    """--reference-stream s:0 with --audio-language should resolve audio."""
    from ffsubsync.ffsubsync import make_reference_pipe

    mock_probe.return_value = _mkprobe(SAMPLE_STREAMS)
    args = argparse.Namespace(
        reference="movie.mkv",
        reference_stream="s:0",
        audio_language="eng",
        audio_title=None,
        multi_segment_sync=False,
        vad=None,
        frame_rate=100,
        non_speech_label=0,
        start_seconds=0,
        ffmpeg_path=None,
        vlc_mode=False,
        gui_mode=False,
        max_duration_seconds=None,
        extract_audio_first=False,
        reference_encoding=None,
    )
    pipe = make_reference_pipe(args)
    st = pipe.named_steps["speech_extract"]
    # ref_stream should be overridden to the eng audio stream
    assert st.ref_stream == "0:a:1"
