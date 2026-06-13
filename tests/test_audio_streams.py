# -*- coding: utf-8 -*-
"""Audio-track diagnostics / selection, exercised entirely against mock ffprobe.

These tests never invoke a real ffmpeg/ffprobe: ``ffmpeg.probe`` is patched to
return canned stream dictionaries shaped like real ffprobe JSON, so we can assert
that language/title selection resolves to the correct ``0:a:N`` and that it flows
all the way into ffmpeg's ``-map`` argument -- while also pinning down that the
old explicit ``--reference-stream`` usage still works without probing at all.
"""
from unittest.mock import patch

import pytest

from ffsubsync.constants import DEFAULT_FRAME_RATE, SAMPLE_RATE
from ffsubsync.ffsubsync import (
    _resolve_reference_stream,
    _run_impl,
    make_parser,
    make_reference_pipe,
    validate_args,
)
from ffsubsync.speech_transformers import (
    AudioStreamInfo,
    VideoSpeechTransformer,
    format_audio_streams,
    probe_audio_streams,
    select_audio_stream,
)


# --------------------------------------------------------------------------- #
# helpers for building fake ffprobe output                                     #
# --------------------------------------------------------------------------- #
def _audio(index, language=None, title=None, codec="aac", channels=2, default=0):
    stream = {
        "index": index,
        "codec_type": "audio",
        "codec_name": codec,
        "channels": channels,
        "disposition": {"default": default},
    }
    tags = {}
    if language is not None:
        tags["language"] = language
    if title is not None:
        tags["title"] = title
    if tags:
        stream["tags"] = tags
    return stream


def _video(index):
    return {"index": index, "codec_type": "video", "codec_name": "h264"}


def _subtitle(index):
    return {"index": index, "codec_type": "subtitle", "codec_name": "subrip"}


def _info(audio_index, language=None, title=None):
    return AudioStreamInfo(
        audio_index=audio_index,
        stream_index=audio_index,
        codec_name="aac",
        channels=2,
        language=language,
        title=title,
        is_default=False,
    )


def _args(*argv):
    return make_parser().parse_args(list(argv))


# --------------------------------------------------------------------------- #
# probe_audio_streams                                                          #
# --------------------------------------------------------------------------- #
@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_probe_assigns_audio_relative_indices(mock_probe, _mock_bin):
    # absolute indices: video=0, audio=1, subtitle=2, audio=3
    mock_probe.return_value = {
        "streams": [
            _video(0),
            _audio(1, language="eng"),
            _subtitle(2),
            _audio(3, language="jpn"),
        ]
    }
    streams = probe_audio_streams("movie.mkv")
    assert [s.audio_index for s in streams] == [0, 1]
    assert [s.stream_index for s in streams] == [1, 3]
    assert [s.map_specifier for s in streams] == ["0:a:0", "0:a:1"]
    assert [s.language for s in streams] == ["eng", "jpn"]


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_probe_parses_tags_disposition_and_channels(mock_probe, _mock_bin):
    mock_probe.return_value = {
        "streams": [
            _audio(0, language="eng", title="Stereo", codec="ac3", channels=6, default=1)
        ]
    }
    (s,) = probe_audio_streams("movie.mkv")
    assert s.language == "eng"
    assert s.title == "Stereo"
    assert s.codec_name == "ac3"
    assert s.channels == 6 and isinstance(s.channels, int)
    assert s.is_default is True


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_probe_handles_missing_tags(mock_probe, _mock_bin):
    mock_probe.return_value = {"streams": [_audio(0)]}  # no tags at all
    (s,) = probe_audio_streams("movie.mkv")
    assert s.language is None and s.title is None and s.is_default is False


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_probe_tag_keys_are_case_insensitive(mock_probe, _mock_bin):
    # some containers emit upper-cased tag keys
    mock_probe.return_value = {
        "streams": [
            {
                "index": 0,
                "codec_type": "audio",
                "codec_name": "aac",
                "channels": 2,
                "tags": {"LANGUAGE": "Eng", "TITLE": "Main"},
            }
        ]
    }
    (s,) = probe_audio_streams("movie.mkv")
    assert s.language == "Eng"
    assert s.title == "Main"


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_probe_returns_empty_when_no_audio(mock_probe, _mock_bin):
    mock_probe.return_value = {"streams": [_video(0), _subtitle(1)]}
    assert probe_audio_streams("movie.mkv") == []


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_probe_raises_valueerror_on_ffprobe_failure(mock_probe, _mock_bin):
    mock_probe.side_effect = Exception("ffprobe not found")
    with pytest.raises(ValueError, match="ffprobe failed to read audio streams"):
        probe_audio_streams("movie.mkv")


@patch("ffsubsync.speech_transformers.ffmpeg_bin_path", return_value="ffprobe")
@patch("ffsubsync.speech_transformers.ffmpeg.probe")
def test_probe_passes_ffprobe_cmd_through(mock_probe, mock_bin):
    mock_probe.return_value = {"streams": [_audio(0)]}
    probe_audio_streams("movie.mkv", ffmpeg_path="/opt/ff", gui_mode=True)
    # the ffprobe binary is resolved via ffmpeg_bin_path and handed to ffmpeg.probe
    mock_bin.assert_called_once_with(
        "ffprobe", True, ffmpeg_resources_path="/opt/ff"
    )
    _, kwargs = mock_probe.call_args
    assert kwargs["cmd"] == "ffprobe"


# --------------------------------------------------------------------------- #
# select_audio_stream                                                          #
# --------------------------------------------------------------------------- #
def test_select_by_language_is_exact_but_case_insensitive():
    streams = [_info(0, language="eng"), _info(1, language="jpn")]
    assert select_audio_stream(streams, language="JPN").audio_index == 1
    assert select_audio_stream(streams, language="eng").audio_index == 0


def test_select_language_does_not_partial_match():
    # "en" must not match "eng" (exact-code policy)
    streams = [_info(0, language="eng")]
    with pytest.raises(ValueError, match="no audio stream matched"):
        select_audio_stream(streams, language="en")


def test_select_by_title_is_substring_case_insensitive():
    streams = [
        _info(0, title="Main Audio"),
        _info(1, title="Director Commentary"),
    ]
    assert select_audio_stream(streams, title="commentary").audio_index == 1


def test_select_language_and_title_must_both_match():
    streams = [
        _info(0, language="eng", title="Main"),
        _info(1, language="eng", title="Commentary"),
        _info(2, language="jpn", title="Commentary"),
    ]
    s = select_audio_stream(streams, language="eng", title="commentary")
    assert s.audio_index == 1


def test_select_returns_first_when_multiple_match():
    streams = [_info(0, language="eng"), _info(1, language="eng")]
    assert select_audio_stream(streams, language="eng").audio_index == 0


def test_select_raises_and_lists_available_when_no_match():
    streams = [_info(0, language="eng", title="Main")]
    with pytest.raises(ValueError) as excinfo:
        select_audio_stream(streams, language="fra")
    msg = str(excinfo.value)
    assert "no audio stream matched" in msg
    assert "0:a:0" in msg  # the failure doubles as a diagnostic listing


def test_select_requires_a_criterion():
    with pytest.raises(ValueError, match="requires a language or title"):
        select_audio_stream([_info(0, language="eng")])


# --------------------------------------------------------------------------- #
# format_audio_streams                                                         #
# --------------------------------------------------------------------------- #
def test_format_empty_streams():
    assert format_audio_streams([]) == "(no audio streams found)"


def test_format_includes_map_specifier_and_fields():
    streams = [
        AudioStreamInfo(0, 1, "aac", 2, "eng", "Main", True),
        AudioStreamInfo(1, 3, "ac3", 6, "jpn", "Commentary", False),
    ]
    out = format_audio_streams(streams)
    assert "0:a:0" in out and "0:a:1" in out
    assert "eng" in out and "jpn" in out
    assert "Commentary" in out
    assert "yes" in out  # default disposition marker


# --------------------------------------------------------------------------- #
# _resolve_reference_stream (precedence + backwards-compat)                    #
# --------------------------------------------------------------------------- #
def test_resolve_explicit_stream_passthrough_without_probing():
    args = _args("movie.mkv", "--reference-stream", "a:2")

    def _boom(*a, **k):
        raise AssertionError("explicit --reference-stream must not probe")

    with patch("ffsubsync.ffsubsync.probe_audio_streams", _boom):
        assert _resolve_reference_stream(args) == "0:a:2"


def test_resolve_explicit_stream_already_prefixed():
    args = _args("movie.mkv", "--reference-stream", "0:a:2")
    assert _resolve_reference_stream(args) == "0:a:2"


def test_resolve_explicit_subtitle_stream_passthrough():
    args = _args("movie.mkv", "--reference-stream", "s:0")
    assert _resolve_reference_stream(args) == "0:s:0"


def test_resolve_returns_none_when_nothing_requested():
    assert _resolve_reference_stream(_args("movie.mkv")) is None


def test_resolve_language_resolves_to_map_specifier():
    args = _args("movie.mkv", "--reference-language", "jpn")
    streams = [_info(0, language="eng"), _info(1, language="jpn")]
    with patch("ffsubsync.ffsubsync.probe_audio_streams", return_value=streams):
        assert _resolve_reference_stream(args) == "0:a:1"


def test_resolve_title_resolves_to_map_specifier():
    args = _args("movie.mkv", "--reference-title", "commentary")
    streams = [_info(0, title="Main"), _info(1, title="Director Commentary")]
    with patch("ffsubsync.ffsubsync.probe_audio_streams", return_value=streams):
        assert _resolve_reference_stream(args) == "0:a:1"


def test_resolve_raises_when_reference_has_no_audio():
    args = _args("movie.mkv", "--reference-language", "eng")
    with patch("ffsubsync.ffsubsync.probe_audio_streams", return_value=[]):
        with pytest.raises(ValueError, match="no audio streams found"):
            _resolve_reference_stream(args)


# --------------------------------------------------------------------------- #
# end-to-end: selection -> ref_stream -> ffmpeg -map                          #
# --------------------------------------------------------------------------- #
def _audio_transformer(ref_stream):
    return VideoSpeechTransformer(
        vad="webrtc",
        sample_rate=SAMPLE_RATE,
        frame_rate=DEFAULT_FRAME_RATE,
        non_speech_label=0.0,
        ref_stream=ref_stream,
    )


def test_build_ffmpeg_args_maps_selected_audio_stream():
    args = _audio_transformer("0:a:1")._build_ffmpeg_args("movie.mkv")
    assert "-map" in args
    assert args[args.index("-map") + 1] == "0:a:1"


def test_build_ffmpeg_args_does_not_map_subtitle_stream_as_audio():
    # a subtitle specifier is not an audio map; the audio path leaves it out
    args = _audio_transformer("0:s:0")._build_ffmpeg_args("movie.mkv")
    assert "-map" not in args


def test_language_selection_flows_into_map_via_make_reference_pipe():
    args = _args("movie.mkv", "--reference-language", "jpn", "--vad", "webrtc")
    streams = [_info(0, language="eng"), _info(1, language="jpn")]
    with patch("ffsubsync.ffsubsync.probe_audio_streams", return_value=streams):
        transformer = make_reference_pipe(args).named_steps["speech_extract"]
    assert transformer.ref_stream == "0:a:1"
    ffmpeg_args = transformer._build_ffmpeg_args("movie.mkv")
    assert ffmpeg_args[ffmpeg_args.index("-map") + 1] == "0:a:1"


def test_explicit_reference_stream_still_maps_without_probing():
    """The pre-existing --reference-stream path must remain intact."""
    args = _args("movie.mkv", "--reference-stream", "a:2", "--vad", "webrtc")

    def _boom(*a, **k):
        raise AssertionError("explicit --reference-stream must not probe")

    with patch("ffsubsync.ffsubsync.probe_audio_streams", _boom):
        transformer = make_reference_pipe(args).named_steps["speech_extract"]
    assert transformer.ref_stream == "0:a:2"
    ffmpeg_args = transformer._build_ffmpeg_args("movie.mkv")
    assert ffmpeg_args[ffmpeg_args.index("-map") + 1] == "0:a:2"


# --------------------------------------------------------------------------- #
# --list-audio-streams action                                                  #
# --------------------------------------------------------------------------- #
def test_run_impl_list_audio_prints_table_and_exits(capsys):
    args = _args("movie.mkv", "--list-audio-streams")
    streams = [
        _info(0, language="eng", title="Main"),
        _info(1, language="jpn", title="Commentary"),
    ]
    result = {"retval": 0}
    with patch("ffsubsync.ffsubsync.probe_audio_streams", return_value=streams):
        handled = _run_impl(args, result)
    assert handled is True
    assert result["retval"] == 0
    out = capsys.readouterr().out
    assert "0:a:0" in out and "0:a:1" in out
    assert "Commentary" in out


def test_run_impl_list_audio_handles_no_audio(capsys):
    args = _args("movie.mkv", "--list-audio-streams")
    with patch("ffsubsync.ffsubsync.probe_audio_streams", return_value=[]):
        assert _run_impl(args, {"retval": 0}) is True
    assert "(no audio streams found)" in capsys.readouterr().out


# --------------------------------------------------------------------------- #
# argument parsing + validation                                               #
# --------------------------------------------------------------------------- #
def test_cli_parses_selection_and_listing_flags():
    args = _args(
        "movie.mkv", "--reference-language", "eng", "--reference-title", "Main"
    )
    assert args.reference_language == "eng"
    assert args.reference_title == "Main"
    # aliases resolve to the same destinations
    assert _args("movie.mkv", "--ref-lang", "jpn").reference_language == "jpn"
    assert _args("movie.mkv", "--ref-title", "X").reference_title == "X"
    assert _args("movie.mkv", "--list-audio").list_audio_streams is True
    assert _args("movie.mkv").list_audio_streams is False


def test_validate_rejects_reference_stream_with_language():
    args = _args("movie.mkv", "--reference-stream", "a:1", "--reference-language", "eng")
    with pytest.raises(ValueError, match="cannot be combined"):
        validate_args(args)


def test_validate_rejects_reference_stream_with_title():
    args = _args("movie.mkv", "--reference-stream", "a:1", "--reference-title", "x")
    with pytest.raises(ValueError, match="cannot be combined"):
        validate_args(args)


def test_validate_allows_language_with_title(monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)  # skip srt auto-detect
    args = _args("movie.mkv", "--reference-language", "eng", "--reference-title", "x")
    validate_args(args)  # must not raise


def test_validate_list_audio_requires_reference():
    args = _args("--list-audio-streams")
    assert args.reference is None
    with pytest.raises(ValueError, match="required for --list-audio-streams"):
        validate_args(args)
