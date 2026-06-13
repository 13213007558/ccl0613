# -*- coding: utf-8 -*-
"""Treat WebVTT (``.vtt``) as a first-class subtitle format.

These tests pin the three user-facing capabilities that make ``.vtt`` a peer of
``.srt``/``.ass``/``.ssa``: it can be used as a sync *reference*, as a sync
*input*, and as an *output* selected purely by the ``-o`` file extension. They
also guard that the existing SRT/ASS/SSA conversions keep working.
"""
import re
from io import BytesIO

import pysubs2
import pytest

from ffsubsync.constants import SUBTITLE_EXTENSIONS
from ffsubsync.ffsubsync import _ref_format, make_parser, make_reference_pipe
from ffsubsync.subtitle_parser import GenericSubtitleParser


# (start_ms, end_ms, text) -- all timestamps are centisecond-aligned so that the
# centisecond-precision ASS/SSA formats round-trip exactly alongside the
# millisecond-precision SRT/VTT formats.
_CUES = [
    (180, 1500, "Previously on your favorite show"),
    (1800, 4550, "Oh hi, Mark."),
    (4650, 6060, "You are tearing me apart, Lisa!"),
]

FAKE_VTT = b"""WEBVTT

00:00:00.180 --> 00:00:01.500
Previously on your favorite show

00:00:01.800 --> 00:00:04.550
Oh hi, Mark.

00:00:04.650 --> 00:00:06.060
You are tearing me apart, Lisa!
"""

FAKE_SRT = b"""1
00:00:00,180 --> 00:00:01,500
Previously on your favorite show

2
00:00:01,800 --> 00:00:04,550
Oh hi, Mark.

3
00:00:04,650 --> 00:00:06,060
You are tearing me apart, Lisa!
"""


def _build_ass_bytes() -> bytes:
    ssaf = pysubs2.SSAFile()
    for start, end, text in _CUES:
        ssaf.append(pysubs2.SSAEvent(start=start, end=end, text=text))
    return ssaf.to_string("ass").encode("utf-8")


def _source_subs(src_fmt):
    data = {"srt": FAKE_SRT, "vtt": FAKE_VTT, "ass": _build_ass_bytes()}[src_fmt]
    parser = GenericSubtitleParser(fmt=src_fmt, encoding="utf-8")
    parser.fit(BytesIO(data))
    return parser.subs_


# Which parser format to use when reading an output file back in.
_REPARSE_FMT = {"srt": "srt", "vtt": "vtt", "ass": "ass", "ssa": "ass"}


def _reparse(path, out_ext):
    parser = GenericSubtitleParser(fmt=_REPARSE_FMT[out_ext], encoding="utf-8")
    parser.fit(str(path))
    return list(parser.subs_)


def test_parser_reads_webvtt():
    parser = GenericSubtitleParser(fmt="vtt", encoding="utf-8")
    parser.fit(BytesIO(FAKE_VTT))
    subs = list(parser.subs_)
    assert len(subs) == 3
    assert subs[0].start.total_seconds() == pytest.approx(0.180, abs=1e-3)
    assert subs[0].end.total_seconds() == pytest.approx(1.500, abs=1e-3)
    assert "Mark" in subs[1].content
    assert "Lisa" in subs[2].content


def test_vtt_is_first_class_extension():
    # The CLI keys "is this a subtitle file?" off SUBTITLE_EXTENSIONS, so vtt
    # must live alongside the other subtitle formats here.
    assert "vtt" in SUBTITLE_EXTENSIONS
    assert _ref_format("movie.vtt") in SUBTITLE_EXTENSIONS


def test_vtt_reference_routes_to_subtitle_pipeline(tmp_path):
    # A .vtt reference must be parsed as subtitles (the pipeline gains a "parse"
    # step), not handed to the video VAD path.
    ref = tmp_path / "ref.vtt"
    ref.write_bytes(FAKE_VTT)
    args = make_parser().parse_args([str(ref), "-i", "in.srt", "-o", "out.srt"])
    pipe = make_reference_pipe(args)
    assert "parse" in pipe.named_steps


def test_video_reference_does_not_route_to_subtitle_pipeline(tmp_path):
    # Contrast: a video reference has no "parse" step; it goes through the
    # speech-extraction (VAD) path instead. Guards against over-broad matching.
    ref = tmp_path / "ref.mkv"
    ref.write_bytes(b"\x00")
    args = make_parser().parse_args([str(ref), "-i", "in.srt", "-o", "out.srt"])
    pipe = make_reference_pipe(args)
    assert "parse" not in pipe.named_steps
    assert "speech_extract" in pipe.named_steps


@pytest.mark.parametrize("src_fmt", ["srt", "vtt", "ass"])
@pytest.mark.parametrize("out_ext", ["srt", "vtt", "ass", "ssa"])
def test_cross_format_write_by_extension(tmp_path, src_fmt, out_ext):
    """Output format follows the file extension for every source/target pair.

    This is the core "first-class vtt" guarantee (vtt in and vtt out) plus a
    regression guard that the pre-existing srt<->ass/ssa conversions are intact.
    """
    subs = _source_subs(src_fmt)
    out = tmp_path / ("out." + out_ext)
    subs.write_file(str(out))
    text = out.read_text(encoding="utf-8")

    # The written bytes are actually in the requested format.
    if out_ext == "vtt":
        assert text.lstrip().startswith("WEBVTT")
    elif out_ext == "srt":
        assert re.search(r"\d\d:\d\d:\d\d,\d\d\d", text) is not None
    else:  # ass / ssa
        assert "[Events]" in text

    # ...and re-reading it preserves every cue's timing and text.
    cues = _reparse(out, out_ext)
    assert len(cues) == 3
    for (start_ms, end_ms, expected_text), cue in zip(_CUES, cues):
        assert cue.start.total_seconds() * 1000 == pytest.approx(start_ms, abs=6)
        assert cue.end.total_seconds() * 1000 == pytest.approx(end_ms, abs=6)
        # plain text survives every conversion (markup tags may be re-encoded)
        assert expected_text.split()[0] in cue.content
