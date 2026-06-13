# -*- coding: utf-8 -*-
from unittest.mock import patch

import pytest

from ffsubsync.speech_transformers import (
    _get_pgs_timings_via_ffprobe,
    find_pgs_stream,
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


# ---------------------------------------------------------------------------
# Helpers for find_pgs_stream tests
# ---------------------------------------------------------------------------


def _mk_stream(
    codec_type,
    codec_name,
    index,
    language=None,
    title=None,
):
    """Build a minimal ffprobe stream dict with optional tags."""
    stream = {
        "index": index,
        "codec_type": codec_type,
        "codec_name": codec_name,
    }
    tags = {}
    if language is not None:
        tags["language"] = language
    if title is not None:
        tags["title"] = title
    if tags:
        stream["tags"] = tags
    return stream


def _probe_with(streams):
    """Return an ffprobe-style result dict from a list of stream dicts."""
    return {"streams": streams}


# A realistic multi-stream MKV with two PGS tracks and one SRT track.
_MULTI_SUB_STREAMS = [
    _mk_stream("video", "h264", 0),
    _mk_stream("audio", "aac", 1),
    _mk_stream("subtitle", "subrip", 2, language="eng", title="English"),
    _mk_stream(
        "subtitle",
        "hdmv_pgs_subtitle",
        3,
        language="eng",
        title="English",
    ),
    _mk_stream(
        "subtitle",
        "hdmv_pgs_subtitle",
        4,
        language="jpn",
        title="Japanese Commentary",
    ),
]


# ---------------------------------------------------------------------------
# find_pgs_stream — auto-detect (no selector) preserves legacy behaviour
# ---------------------------------------------------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_auto_returns_first_pgs(mock_probe, mock_bin):
    """Without a selector, the first PGS stream is returned (unchanged behaviour)."""
    mock_probe.return_value = _probe_with(_MULTI_SUB_STREAMS)
    result = find_pgs_stream("test.mkv")
    # sub_index counts only subtitle streams: subrip=s:0, first PGS=s:1
    assert result == "0:s:1"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_auto_single_pgs(mock_probe, mock_bin):
    mock_probe.return_value = _probe_with(
        [
            _mk_stream("video", "h264", 0),
            _mk_stream("subtitle", "hdmv_pgs_subtitle", 1, language="eng"),
        ]
    )
    assert find_pgs_stream("test.mkv") == "0:s:0"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_no_pgs_streams_at_all(mock_probe, mock_bin):
    """Returns None when the file has no PGS subtitle streams."""
    mock_probe.return_value = _probe_with(
        [
            _mk_stream("video", "h264", 0),
            _mk_stream("audio", "aac", 1),
            _mk_stream("subtitle", "subrip", 2, language="eng"),
        ]
    )
    assert find_pgs_stream("test.mkv") is None


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_no_pgs_streams_with_selector(mock_probe, mock_bin):
    """With a selector, still returns None when no PGS streams exist at all."""
    mock_probe.return_value = _probe_with(
        [_mk_stream("video", "h264", 0)]
    )
    assert find_pgs_stream("test.mkv", selector="eng") is None


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_ffprobe_failure_returns_none(mock_probe, mock_bin):
    """ffprobe raising an exception is handled gracefully."""
    mock_probe.side_effect = Exception("ffprobe not found")
    assert find_pgs_stream("test.mkv") is None
    assert find_pgs_stream("test.mkv", selector="eng") is None


# ---------------------------------------------------------------------------
# find_pgs_stream — language selector
# ---------------------------------------------------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_by_language_exact(mock_probe, mock_bin):
    """Language selector matches the stream whose tags.language is exact."""
    mock_probe.return_value = _probe_with(_MULTI_SUB_STREAMS)
    # Only the Japanese PGS stream has language=jpn
    assert find_pgs_stream("test.mkv", selector="jpn") == "0:s:2"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_by_language_case_insensitive(mock_probe, mock_bin):
    """Language matching is case-insensitive (user may type ENG or Eng)."""
    mock_probe.return_value = _probe_with(
        [
            _mk_stream("subtitle", "hdmv_pgs_subtitle", 0, language="ENG"),
        ]
    )
    assert find_pgs_stream("test.mkv", selector="eng") == "0:s:0"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_by_language_no_match_returns_none(mock_probe, mock_bin):
    mock_probe.return_value = _probe_with(_MULTI_SUB_STREAMS)
    # "fra" is not present among the PGS tracks
    assert find_pgs_stream("test.mkv", selector="fra") is None


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_by_language_ambiguous_returns_none(mock_probe, mock_bin):
    """Two PGS streams with the same language → ambiguous → None."""
    streams = [
        _mk_stream("subtitle", "hdmv_pgs_subtitle", 0, language="eng", title="SDH"),
        _mk_stream(
            "subtitle", "hdmv_pgs_subtitle", 1, language="eng", title="Normal"
        ),
    ]
    mock_probe.return_value = _probe_with(streams)
    # Both streams match language=eng → ambiguous
    assert find_pgs_stream("test.mkv", selector="eng") is None


# ---------------------------------------------------------------------------
# find_pgs_stream — title selector (substring, case-insensitive)
# ---------------------------------------------------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_by_title_substring(mock_probe, mock_bin):
    mock_probe.return_value = _probe_with(_MULTI_SUB_STREAMS)
    # Only the Japanese stream title contains "commentary"
    assert find_pgs_stream("test.mkv", selector="commentary") == "0:s:2"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_by_title_case_insensitive(mock_probe, mock_bin):
    streams = [
        _mk_stream(
            "subtitle",
            "hdmv_pgs_subtitle",
            0,
            language="eng",
            title="English SDH",
        ),
        _mk_stream(
            "subtitle",
            "hdmv_pgs_subtitle",
            1,
            language="eng",
            title="Director Commentary",
        ),
    ]
    mock_probe.return_value = _probe_with(streams)
    # "commentary" is a substring of "Director Commentary" (case-insensitive)
    assert find_pgs_stream("test.mkv", selector="Commentary") == "0:s:1"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_by_title_no_match_returns_none(mock_probe, mock_bin):
    mock_probe.return_value = _probe_with(_MULTI_SUB_STREAMS)
    assert find_pgs_stream("test.mkv", selector="directors") is None


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_by_title_ambiguous_returns_none(mock_probe, mock_bin):
    """Two PGS streams whose titles both contain the selector → ambiguous."""
    streams = [
        _mk_stream(
            "subtitle",
            "hdmv_pgs_subtitle",
            0,
            language="eng",
            title="English Commentary",
        ),
        _mk_stream(
            "subtitle",
            "hdmv_pgs_subtitle",
            1,
            language="jpn",
            title="Japanese Commentary",
        ),
    ]
    mock_probe.return_value = _probe_with(streams)
    assert find_pgs_stream("test.mkv", selector="commentary") is None


# ---------------------------------------------------------------------------
# find_pgs_stream — selector ignores non-PGS subtitle streams for sub_index
# ---------------------------------------------------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_sub_index_skips_non_pgs_subtitle_streams(mock_probe, mock_bin):
    """sub_index counts ALL subtitle streams (ffmpeg's s:N), not just PGS ones."""
    streams = [
        _mk_stream("video", "h264", 0),
        _mk_stream("subtitle", "subrip", 1, language="eng"),  # s:0 (non-PGS)
        _mk_stream("subtitle", "subrip", 2, language="fra"),  # s:1 (non-PGS)
        _mk_stream(
            "subtitle", "hdmv_pgs_subtitle", 3, language="jpn"
        ),  # s:2 (PGS — 3rd subtitle stream overall)
    ]
    mock_probe.return_value = _probe_with(streams)
    # The PGS track is the third subtitle stream → s:2
    assert find_pgs_stream("test.mkv", selector="jpn") == "0:s:2"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_sub_index_with_multiple_pgs(mock_probe, mock_bin):
    """s:N counts every subtitle stream; non-PGS streams still consume indices."""
    streams = [
        _mk_stream("subtitle", "subrip", 0),                          # s:0 (non-PGS)
        _mk_stream(
            "subtitle", "hdmv_pgs_subtitle", 1, language="eng", title="English"
        ),                                                             # s:1 (PGS)
        _mk_stream("subtitle", "subrip", 2),                          # s:2 (non-PGS)
        _mk_stream(
            "subtitle", "hdmv_pgs_subtitle", 3, language="jpn", title="Japanese"
        ),                                                             # s:3 (PGS)
        _mk_stream(
            "subtitle", "hdmv_pgs_subtitle", 4, language="fra", title="French"
        ),                                                             # s:4 (PGS)
    ]
    mock_probe.return_value = _probe_with(streams)
    assert find_pgs_stream("test.mkv", selector="eng") == "0:s:1"
    assert find_pgs_stream("test.mkv", selector="jpn") == "0:s:3"
    assert find_pgs_stream("test.mkv", selector="fra") == "0:s:4"


# ---------------------------------------------------------------------------
# find_pgs_stream — streams with no tags at all
# ---------------------------------------------------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_stream_with_no_tags_auto_still_works(mock_probe, mock_bin):
    """Auto-detect returns the first PGS stream even when it has no tags."""
    streams = [
        _mk_stream("subtitle", "hdmv_pgs_subtitle", 0),  # no tags
    ]
    mock_probe.return_value = _probe_with(streams)
    assert find_pgs_stream("test.mkv") == "0:s:0"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_stream_with_no_tags_selector_returns_none(mock_probe, mock_bin):
    """A selector cannot match a stream that has no tags."""
    streams = [
        _mk_stream("subtitle", "hdmv_pgs_subtitle", 0),  # no tags
    ]
    mock_probe.return_value = _probe_with(streams)
    assert find_pgs_stream("test.mkv", selector="eng") is None


# ---------------------------------------------------------------------------
# find_pgs_stream — language OR title match (either is sufficient)
# ---------------------------------------------------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_find_selector_matches_language_or_title(mock_probe, mock_bin):
    """A selector matches if either language or title matches."""
    streams = [
        # This stream has no language tag but its title contains "eng"
        _mk_stream(
            "subtitle", "hdmv_pgs_subtitle", 0, title="Eng Forced"
        ),
        # This stream has language=eng but title doesn't contain "eng"
        _mk_stream(
            "subtitle", "hdmv_pgs_subtitle", 1, language="eng", title="Normal"
        ),
    ]
    mock_probe.return_value = _probe_with(streams)
    # "eng" matches both streams (language on second, title-substring on first)
    # → ambiguous
    assert find_pgs_stream("test.mkv", selector="eng") is None

    # A more specific title only matches the first
    assert find_pgs_stream("test.mkv", selector="forced") == "0:s:0"


# ---------------------------------------------------------------------------
# PGSSpeechTransformer — selector integration
# ---------------------------------------------------------------------------


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_pgs_transformer_uses_selector(mock_probe, mock_bin):
    """PGSSpeechTransformer passes the selector through to find_pgs_stream."""
    # First probe call: find_pgs_stream (returns stream list)
    # Second probe call: _get_pgs_timings_via_ffprobe (returns packets)
    streams = [
        _mk_stream("video", "h264", 0),
        _mk_stream(
            "subtitle", "hdmv_pgs_subtitle", 1, language="jpn", title="Japanese"
        ),
    ]

    def probe_side_effect(*args, **kwargs):
        # show_packets kwarg present → timing probe; otherwise → stream probe
        if "show_packets" in kwargs:
            return {
                "packets": [
                    _make_packet(1.0, 2.0, 500),
                    _make_packet(5.0, 1.0, 600),
                ]
            }
        return _probe_with(streams)

    mock_probe.side_effect = probe_side_effect

    from ffsubsync.speech_transformers import PGSSpeechTransformer

    transformer = PGSSpeechTransformer(
        sample_rate=100,
        ref_stream=None,
        selector="jpn",
    )
    transformer.fit("test.mkv")

    # Verify the first probe call (find_pgs_stream) was made without
    # show_packets, and the second (timings) was made with select_streams
    assert mock_probe.call_count == 2
    first_call_kwargs = mock_probe.call_args_list[0][1]
    second_call_kwargs = mock_probe.call_args_list[1][1]
    assert "show_packets" not in first_call_kwargs
    assert second_call_kwargs.get("select_streams") == "s:0"  # stripped 0: prefix
    assert transformer.pgs_speech_results_ is not None


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_pgs_transformer_selector_no_match_raises(mock_probe, mock_bin):
    """PGSSpeechTransformer raises ValueError when no stream matches selector."""
    streams = [
        _mk_stream(
            "subtitle", "hdmv_pgs_subtitle", 0, language="jpn", title="Japanese"
        ),
    ]
    mock_probe.return_value = _probe_with(streams)

    from ffsubsync.speech_transformers import PGSSpeechTransformer

    transformer = PGSSpeechTransformer(
        sample_rate=100,
        ref_stream=None,
        selector="fra",  # no match
    )
    with pytest.raises(ValueError, match=r"No PGS stream matching selector 'fra'"):
        transformer.fit("test.mkv")


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_pgs_transformer_explicit_stream_ignores_selector(mock_probe, mock_bin):
    """When ref_stream is given explicitly, selector is not used."""
    # Only one PGS stream; selector would not match it, but explicit ref_stream wins.
    mock_probe.return_value = {
        "packets": [_make_packet(0.0, 1.0, 500)]
    }

    from ffsubsync.speech_transformers import PGSSpeechTransformer

    transformer = PGSSpeechTransformer(
        sample_rate=100,
        ref_stream="0:s:0",
        selector="nonexistent",  # ignored because ref_stream is explicit
    )
    transformer.fit("test.mkv")
    assert transformer.pgs_speech_results_ is not None


# ---------------------------------------------------------------------------
# _STREAM_SPEC_RE — stream-specifier detection helper in ffsubsync.py
# ---------------------------------------------------------------------------


def test_stream_spec_regex():
    """The regex used to distinguish stream specifiers from metadata selectors."""
    from ffsubsync.ffsubsync import _STREAM_SPEC_RE

    # Should match (stream specifiers)
    assert _STREAM_SPEC_RE.match("s:0")
    assert _STREAM_SPEC_RE.match("s:12")
    assert _STREAM_SPEC_RE.match("0:s:0")
    assert _STREAM_SPEC_RE.match("0:s:2")
    assert _STREAM_SPEC_RE.match("3")
    assert _STREAM_SPEC_RE.match("0:3")

    # Should NOT match (metadata selectors)
    assert not _STREAM_SPEC_RE.match("eng")
    assert not _STREAM_SPEC_RE.match("commentary")
    assert not _STREAM_SPEC_RE.match("English SDH")
    assert not _STREAM_SPEC_RE.match("jpn")
    assert not _STREAM_SPEC_RE.match("s:abc")
    assert not _STREAM_SPEC_RE.match("a:0")  # audio, not subtitle — treated as selector
