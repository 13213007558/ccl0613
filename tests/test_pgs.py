# -*- coding: utf-8 -*-
from unittest.mock import patch

import pytest

from ffsubsync.constants import SAMPLE_RATE
from ffsubsync.speech_transformers import (
    PGSSpeechTransformer,
    _get_pgs_timings_via_ffprobe,
    find_pgs_stream,
    is_pgs_metadata_selector,
    select_pgs_stream_by_metadata,
)


def _make_packet(pts_time, duration_time, size):
    return {
        "pts_time": str(pts_time),
        "duration_time": "N/A" if duration_time is None else str(duration_time),
        "size": str(size),
    }


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_basic(mock_probe, mock_bin):
    mock_probe.return_value = {
        "packets": [
            _make_packet(1.0, 2.5, 1000),
            _make_packet(5.0, 1.0, 800),
        ]
    }
    result = _get_pgs_timings_via_ffprobe("test.mkv", "0:s:0")
    assert result == [(1.0, 3.5), (5.0, 6.0)]


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_strips_0_prefix_from_stream(mock_probe, mock_bin):
    """'0:s:0' should be passed to ffprobe as 's:0'."""
    mock_probe.return_value = {"packets": [_make_packet(0.0, 1.0, 100)]}
    _get_pgs_timings_via_ffprobe("test.mkv", "0:s:0")
    _, kwargs = mock_probe.call_args
    assert kwargs["select_streams"] == "s:0"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_stream_without_prefix_unchanged(mock_probe, mock_bin):
    mock_probe.return_value = {"packets": [_make_packet(0.0, 1.0, 100)]}
    _get_pgs_timings_via_ffprobe("test.mkv", "s:1")
    _, kwargs = mock_probe.call_args
    assert kwargs["select_streams"] == "s:1"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_skips_clear_events_small_size(mock_probe, mock_bin):
    """Packets with size <= 50 are clear events and must be skipped."""
    mock_probe.return_value = {
        "packets": [
            _make_packet(1.0, 2.0, 1000),  # show event
            _make_packet(3.0, 0.001, 30),  # clear event, size <= 50
        ]
    }
    result = _get_pgs_timings_via_ffprobe("test.mkv", "0:s:0")
    assert result == [(1.0, 3.0)]


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_skips_na_duration(mock_probe, mock_bin):
    """Packets with duration_time=N/A must be skipped."""
    mock_probe.return_value = {
        "packets": [
            _make_packet(1.0, None, 1000),  # N/A duration
            _make_packet(5.0, 2.0, 900),
        ]
    }
    result = _get_pgs_timings_via_ffprobe("test.mkv", "0:s:0")
    assert result == [(5.0, 7.0)]


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_returns_none_when_no_usable_packets(mock_probe, mock_bin):
    """Returns None if all packets are filtered out."""
    mock_probe.return_value = {
        "packets": [
            _make_packet(1.0, None, 1000),  # N/A duration
            _make_packet(2.0, 1.0, 20),  # too small
        ]
    }
    assert _get_pgs_timings_via_ffprobe("test.mkv", "0:s:0") is None


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_returns_none_on_empty_packets(mock_probe, mock_bin):
    mock_probe.return_value = {"packets": []}
    assert _get_pgs_timings_via_ffprobe("test.mkv", "0:s:0") is None


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_returns_none_when_ffprobe_raises(mock_probe, mock_bin):
    mock_probe.side_effect = Exception("ffprobe not found")
    assert _get_pgs_timings_via_ffprobe("test.mkv", "0:s:0") is None


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_skips_packets_with_missing_fields(mock_probe, mock_bin):
    """Packets missing any required field are silently skipped."""
    mock_probe.return_value = {
        "packets": [
            {"pts_time": "1.0", "duration_time": "2.0"},  # missing size
            {"pts_time": "3.0", "size": "500"},  # missing duration_time
            {"duration_time": "1.0", "size": "500"},  # missing pts_time
            _make_packet(10.0, 1.0, 200),  # valid
        ]
    }
    result = _get_pgs_timings_via_ffprobe("test.mkv", "0:s:0")
    assert result == [(10.0, 11.0)]


def _make_stream(
    codec_name="hdmv_pgs_subtitle",
    index=0,
    language=None,
    title=None,
    codec_type="subtitle",
):
    stream = {"codec_type": codec_type, "codec_name": codec_name, "index": index}
    tags = {}
    if language is not None:
        tags["language"] = language
    if title is not None:
        tags["title"] = title
    if tags:
        stream["tags"] = tags
    return stream


# --- is_pgs_metadata_selector -------------------------------------------------


def test_is_pgs_metadata_selector_recognizes_lang_and_title():
    assert is_pgs_metadata_selector("lang:eng")
    assert is_pgs_metadata_selector("title:Commentary")
    assert is_pgs_metadata_selector("LANG:eng")  # prefix is case-insensitive
    assert is_pgs_metadata_selector("  title:director ")  # surrounding space ok


def test_is_pgs_metadata_selector_rejects_stream_specifiers():
    assert not is_pgs_metadata_selector("s:2")
    assert not is_pgs_metadata_selector("0:s:2")
    assert not is_pgs_metadata_selector("3")
    assert not is_pgs_metadata_selector("language:eng")  # not the `lang:` prefix


# --- find_pgs_stream ----------------------------------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_pgs_stream_returns_first_counting_all_subs(mock_probe, mock_bin):
    """The s index counts text subs too: a PGS after an SRT is s:1, not s:0."""
    mock_probe.return_value = {
        "streams": [
            _make_stream(codec_name="subrip", index=0),
            _make_stream(codec_name="hdmv_pgs_subtitle", index=1, language="eng"),
            _make_stream(codec_name="hdmv_pgs_subtitle", index=2, language="fre"),
        ]
    }
    assert find_pgs_stream("test.mkv") == "0:s:1"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_pgs_stream_none_when_no_pgs(mock_probe, mock_bin):
    mock_probe.return_value = {"streams": [_make_stream(codec_name="subrip", index=0)]}
    assert find_pgs_stream("test.mkv") is None


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_pgs_stream_none_on_probe_failure(mock_probe, mock_bin):
    mock_probe.side_effect = Exception("ffprobe not found")
    assert find_pgs_stream("test.mkv") is None


# --- select_pgs_stream_by_metadata: language ----------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_select_by_language_code(mock_probe, mock_bin):
    mock_probe.return_value = {
        "streams": [
            _make_stream(index=0, language="eng"),
            _make_stream(index=1, language="fre"),
        ]
    }
    assert select_pgs_stream_by_metadata("test.mkv", "lang:fre") == "0:s:1"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_select_by_language_friendly_name(mock_probe, mock_bin):
    """`lang:english` matches a track whose language tag is `eng`."""
    mock_probe.return_value = {
        "streams": [
            _make_stream(index=0, language="eng"),
            _make_stream(index=1, language="fre"),
        ]
    }
    assert select_pgs_stream_by_metadata("test.mkv", "lang:english") == "0:s:0"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_select_by_language_case_insensitive(mock_probe, mock_bin):
    mock_probe.return_value = {"streams": [_make_stream(index=0, language="eng")]}
    assert select_pgs_stream_by_metadata("test.mkv", "lang:ENG") == "0:s:0"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_select_by_language_counts_text_subs(mock_probe, mock_bin):
    """A PGS track preceded by a text subtitle resolves to s:1, not s:0."""
    mock_probe.return_value = {
        "streams": [
            _make_stream(codec_name="subrip", index=0, language="eng"),
            _make_stream(index=1, language="spa"),
        ]
    }
    assert select_pgs_stream_by_metadata("test.mkv", "lang:spa") == "0:s:1"


# --- select_pgs_stream_by_metadata: title -------------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_select_by_title_substring_case_insensitive(mock_probe, mock_bin):
    mock_probe.return_value = {
        "streams": [
            _make_stream(index=0, language="eng", title="English (SDH)"),
            _make_stream(index=1, language="eng", title="Director's Commentary"),
        ]
    }
    assert select_pgs_stream_by_metadata("test.mkv", "title:commentary") == "0:s:1"


# --- select_pgs_stream_by_metadata: error cases -------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_select_not_found_lists_available(mock_probe, mock_bin):
    mock_probe.return_value = {
        "streams": [
            _make_stream(index=0, language="eng", title="English"),
            _make_stream(index=1, language="fre", title="French"),
        ]
    }
    with pytest.raises(ValueError) as exc:
        select_pgs_stream_by_metadata("test.mkv", "lang:jpn")
    msg = str(exc.value)
    assert "No PGS subtitle stream" in msg
    assert "Available PGS streams" in msg
    assert "0:s:0" in msg and "0:s:1" in msg


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_select_ambiguous_language_raises(mock_probe, mock_bin):
    mock_probe.return_value = {
        "streams": [
            _make_stream(index=0, language="eng", title="English"),
            _make_stream(index=1, language="eng", title="English SDH"),
        ]
    }
    with pytest.raises(ValueError) as exc:
        select_pgs_stream_by_metadata("test.mkv", "lang:eng")
    msg = str(exc.value)
    assert "Ambiguous" in msg
    assert "0:s:0" in msg and "0:s:1" in msg


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_select_ambiguous_title_raises(mock_probe, mock_bin):
    mock_probe.return_value = {
        "streams": [
            _make_stream(index=0, title="English Commentary"),
            _make_stream(index=1, title="French Commentary"),
        ]
    }
    with pytest.raises(ValueError) as exc:
        select_pgs_stream_by_metadata("test.mkv", "title:commentary")
    assert "Ambiguous" in str(exc.value)


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_select_no_pgs_streams_raises(mock_probe, mock_bin):
    mock_probe.return_value = {"streams": [_make_stream(codec_name="subrip", index=0)]}
    with pytest.raises(ValueError) as exc:
        select_pgs_stream_by_metadata("test.mkv", "lang:eng")
    assert "No hdmv_pgs_subtitle stream found" in str(exc.value)


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_select_empty_query_raises(mock_probe, mock_bin):
    with pytest.raises(ValueError) as exc:
        select_pgs_stream_by_metadata("test.mkv", "lang:")
    assert "Empty" in str(exc.value)


# --- PGSSpeechTransformer.fit wiring ------------------------------------------


@patch(
    "ffsubsync.speech_transformers._get_pgs_timings_via_ffprobe",
    return_value=[(1.0, 2.0)],
)
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
def test_fit_resolves_language_selector(mock_bin, mock_probe, mock_timings):
    mock_probe.return_value = {
        "streams": [
            _make_stream(index=2, language="eng"),
            _make_stream(index=3, language="fre"),
        ]
    }
    transformer = PGSSpeechTransformer(sample_rate=SAMPLE_RATE, ref_stream="lang:fre")
    transformer.fit("test.mkv")
    # fre is the 2nd subtitle stream -> 0:s:1
    assert mock_timings.call_args[0][1] == "0:s:1"
    assert transformer.transform().sum() > 0


@patch(
    "ffsubsync.speech_transformers._get_pgs_timings_via_ffprobe",
    return_value=[(1.0, 2.0)],
)
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
def test_fit_resolves_title_selector(mock_bin, mock_probe, mock_timings):
    mock_probe.return_value = {
        "streams": [
            _make_stream(index=0, title="English"),
            _make_stream(index=1, title="Director Commentary"),
        ]
    }
    transformer = PGSSpeechTransformer(
        sample_rate=SAMPLE_RATE, ref_stream="title:commentary"
    )
    transformer.fit("test.mkv")
    assert mock_timings.call_args[0][1] == "0:s:1"


@patch(
    "ffsubsync.speech_transformers._get_pgs_timings_via_ffprobe",
    return_value=[(1.0, 2.0)],
)
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
def test_fit_explicit_stream_unchanged(mock_bin, mock_probe, mock_timings):
    transformer = PGSSpeechTransformer(sample_rate=SAMPLE_RATE, ref_stream="0:s:2")
    transformer.fit("test.mkv")
    assert mock_timings.call_args[0][1] == "0:s:2"
    mock_probe.assert_not_called()  # explicit stream needs no metadata probe


@patch(
    "ffsubsync.speech_transformers._get_pgs_timings_via_ffprobe",
    return_value=[(1.0, 2.0)],
)
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
def test_fit_explicit_stream_gets_prefix(mock_bin, mock_probe, mock_timings):
    transformer = PGSSpeechTransformer(sample_rate=SAMPLE_RATE, ref_stream="s:2")
    transformer.fit("test.mkv")
    assert mock_timings.call_args[0][1] == "0:s:2"
    mock_probe.assert_not_called()


@patch(
    "ffsubsync.speech_transformers._get_pgs_timings_via_ffprobe",
    return_value=[(1.0, 2.0)],
)
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
def test_fit_auto_uses_first_pgs(mock_bin, mock_probe, mock_timings):
    mock_probe.return_value = {
        "streams": [
            _make_stream(codec_name="subrip", index=0),
            _make_stream(index=1, language="eng"),
        ]
    }
    transformer = PGSSpeechTransformer(sample_rate=SAMPLE_RATE, ref_stream=None)
    transformer.fit("test.mkv")
    assert mock_timings.call_args[0][1] == "0:s:1"


@patch(
    "ffsubsync.speech_transformers._get_pgs_timings_via_ffprobe",
    return_value=[(1.0, 2.0)],
)
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
def test_fit_ambiguous_selector_raises(mock_bin, mock_probe, mock_timings):
    mock_probe.return_value = {
        "streams": [
            _make_stream(index=0, language="eng"),
            _make_stream(index=1, language="eng"),
        ]
    }
    transformer = PGSSpeechTransformer(sample_rate=SAMPLE_RATE, ref_stream="lang:eng")
    with pytest.raises(ValueError) as exc:
        transformer.fit("test.mkv")
    assert "Ambiguous" in str(exc.value)
    mock_timings.assert_not_called()  # bail out before reading timings
