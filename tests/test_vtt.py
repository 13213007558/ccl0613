# -*- coding: utf-8 -*-
import os
import tempfile
from datetime import timedelta
from io import BytesIO

import pysubs2
import pytest

from ffsubsync.generic_subtitles import GenericSubtitle, GenericSubtitlesFile
from ffsubsync.sklearn_shim import make_pipeline
from ffsubsync.speech_transformers import SubtitleSpeechTransformer
from ffsubsync.subtitle_parser import GenericSubtitleParser
from ffsubsync.subtitle_transformers import SubtitleShifter


fake_vtt = b"""WEBVTT

00:00:00.178 --> 00:00:01.416
<i>Previously on "Your favorite TV show..."</i>

00:00:01.828 --> 00:00:04.549
Oh hi, Mark.

00:00:04.653 --> 00:00:05.306
You are tearing me apart, Lisa!
"""

fake_srt = b"""1
00:00:00,178 --> 00:00:01,416
<i>Previously on "Your favorite TV show..."</i>

2
00:00:01,828 --> 00:00:04,549
Oh hi, Mark.

3
00:00:04,653 --> 00:00:05,306
You are tearing me apart, Lisa!
"""


# -- Parsing tests --


class TestVTTParsing:
    def test_parse_vtt_basic(self):
        parser = GenericSubtitleParser(fmt="vtt")
        parser.fit(BytesIO(fake_vtt))
        assert len(parser.subs_) == 3
        assert parser.subs_._sub_format == "vtt"

    def test_parse_vtt_timestamps(self):
        parser = GenericSubtitleParser(fmt="vtt")
        parser.fit(BytesIO(fake_vtt))
        first = parser.subs_[0]
        assert abs(first.start.total_seconds() - 0.178) < 1e-3
        assert abs(first.end.total_seconds() - 1.416) < 1e-3

    def test_parse_vtt_content(self):
        parser = GenericSubtitleParser(fmt="vtt")
        parser.fit(BytesIO(fake_vtt))
        # pysubs2 strips HTML tags from .text
        assert "Previously on" in parser.subs_[0].content
        assert "Oh hi, Mark." in parser.subs_[1].content

    def test_parse_vtt_start_seconds(self):
        parser_zero = GenericSubtitleParser(fmt="vtt", start_seconds=0)
        parser_zero.fit(BytesIO(fake_vtt))
        parser = GenericSubtitleParser(fmt="vtt", start_seconds=2)
        parser.fit(BytesIO(fake_vtt))
        expected = [
            sub for sub in parser_zero.subs_
            if sub.start >= timedelta(seconds=2)
        ]
        assert all(esub == psub for esub, psub in zip(expected, parser.subs_))
        assert len(parser.subs_) < len(parser_zero.subs_)

    def test_parse_vtt_max_seconds(self):
        parser = GenericSubtitleParser(fmt="vtt", max_subtitle_seconds=1)
        parser.fit(BytesIO(fake_vtt))
        assert max(sub.end - sub.start for sub in parser.subs_) <= timedelta(seconds=1)

    def test_parse_vtt_inner_type(self):
        parser = GenericSubtitleParser(fmt="vtt")
        parser.fit(BytesIO(fake_vtt))
        for sub in parser.subs_:
            assert isinstance(sub.inner, pysubs2.SSAEvent)


# -- Writing tests --


class TestVTTWriting:
    def test_write_vtt_output(self, tmp_path):
        parser = GenericSubtitleParser(fmt="vtt")
        parser.fit(BytesIO(fake_vtt))
        out_path = str(tmp_path / "out.vtt")
        parser.subs_.write_file(out_path)
        with open(out_path, "r") as f:
            content = f.read()
        assert "WEBVTT" in content
        assert "Oh hi, Mark." in content

    def test_write_vtt_roundtrip(self, tmp_path):
        parser = GenericSubtitleParser(fmt="vtt")
        parser.fit(BytesIO(fake_vtt))
        out_path = str(tmp_path / "out.vtt")
        parser.subs_.write_file(out_path)
        parser2 = GenericSubtitleParser(fmt="vtt")
        parser2.fit(out_path)
        assert len(parser2.subs_) == len(parser.subs_)
        for orig, rt in zip(parser.subs_, parser2.subs_):
            assert abs(orig.start.total_seconds() - rt.start.total_seconds()) < 1e-3
            assert abs(orig.end.total_seconds() - rt.end.total_seconds()) < 1e-3


# -- Cross-format conversion tests --


class TestCrossFormatConversion:
    def test_vtt_input_srt_output(self, tmp_path):
        parser = GenericSubtitleParser(fmt="vtt")
        parser.fit(BytesIO(fake_vtt))
        out_path = str(tmp_path / "out.srt")
        parser.subs_.write_file(out_path)
        with open(out_path, "r") as f:
            content = f.read()
        # SRT format should have numbered entries
        assert "1\n" in content or content.startswith("1\n")
        assert "-->" in content
        assert "Oh hi, Mark." in content

    def test_srt_input_vtt_output(self, tmp_path):
        parser = GenericSubtitleParser(fmt="srt")
        parser.fit(BytesIO(fake_srt))
        out_path = str(tmp_path / "out.vtt")
        parser.subs_.write_file(out_path)
        with open(out_path, "r") as f:
            content = f.read()
        assert "WEBVTT" in content
        assert "Oh hi, Mark." in content

    def test_vtt_input_ass_output(self, tmp_path):
        parser = GenericSubtitleParser(fmt="vtt")
        parser.fit(BytesIO(fake_vtt))
        out_path = str(tmp_path / "out.ass")
        parser.subs_.write_file(out_path)
        with open(out_path, "r") as f:
            content = f.read()
        # ASS format has specific headers
        assert "[Script Info]" in content or "[V4+ Styles]" in content or "[Events]" in content
        assert "Oh hi, Mark." in content


# -- Shifting/offset tests with VTT --


class TestVTTShifting:
    def test_offset_vtt(self):
        parser = GenericSubtitleParser(fmt="vtt")
        offseter = SubtitleShifter(1.5)
        pipe = make_pipeline(parser, offseter)
        pipe.fit(BytesIO(fake_vtt))
        for sub_orig, sub_offset in zip(parser.subs_, offseter.subs_):
            assert (
                abs(
                    sub_offset.start.total_seconds()
                    - sub_orig.start.total_seconds()
                    - 1.5
                )
                < 1e-6
            )
            assert (
                abs(sub_offset.end.total_seconds() - sub_orig.end.total_seconds() - 1.5)
                < 1e-6
            )

    def test_speech_extraction_vtt(self):
        parser = GenericSubtitleParser(fmt="vtt")
        extractor = SubtitleSpeechTransformer(sample_rate=100, start_seconds=0)
        pipe = make_pipeline(parser, extractor)
        bitstring = pipe.fit_transform(BytesIO(fake_vtt))
        assert bitstring is not None
        assert len(bitstring) > 0


# -- Merge tests --


class TestVTTMerge:
    def test_merge_with_vtt(self):
        parser = GenericSubtitleParser(fmt="vtt")
        parser.fit(BytesIO(fake_vtt))
        sub1 = parser.subs_[0]
        sub2 = parser.subs_[1]
        merged = sub1.merge_with(sub2)
        assert "Previously on" in merged.content
        assert "Oh hi, Mark." in merged.content
        assert merged.start == sub1.start
        assert merged.end == sub1.end


# -- CLI auto-detection tests for VTT --


class TestVTTAutoDetection:
    def test_detect_vtt_siblings(self, tmp_path):
        from ffsubsync.ffsubsync import _detect_srtin_from_reference

        d = tmp_path / "media"
        d.mkdir()
        (d / "movie.mkv").touch()
        (d / "movie.vtt").touch()
        (d / "movie.en.vtt").touch()
        (d / "movie.synced.vtt").touch()  # excluded: prior output
        (d / "other.vtt").touch()  # excluded: unrelated name

        matched = {
            os.path.basename(p)
            for p in _detect_srtin_from_reference(str(d / "movie.mkv"))
        }
        assert matched == {"movie.vtt", "movie.en.vtt"}

    def test_detect_mixed_srt_vtt_siblings(self, tmp_path):
        from ffsubsync.ffsubsync import _detect_srtin_from_reference

        d = tmp_path / "media"
        d.mkdir()
        (d / "movie.mkv").touch()
        (d / "movie.srt").touch()
        (d / "movie.vtt").touch()
        (d / "movie.en.srt").touch()
        (d / "movie.fr.vtt").touch()

        matched = {
            os.path.basename(p)
            for p in _detect_srtin_from_reference(str(d / "movie.mkv"))
        }
        assert matched == {
            "movie.srt", "movie.vtt", "movie.en.srt", "movie.fr.vtt"
        }

    def test_detect_excludes_synced_vtt(self, tmp_path):
        from ffsubsync.ffsubsync import _detect_srtin_from_reference

        d = tmp_path / "media"
        d.mkdir()
        (d / "movie.mkv").touch()
        (d / "movie.vtt").touch()
        (d / "movie.synced.vtt").touch()

        matched = {
            os.path.basename(p)
            for p in _detect_srtin_from_reference(str(d / "movie.mkv"))
        }
        assert matched == {"movie.vtt"}


# -- _resolve_srtout tests for VTT --


class TestResolveSrtoutVTT:
    def test_resolve_srtout_vtt_input(self):
        import argparse
        from ffsubsync.ffsubsync import _resolve_srtout

        args = argparse.Namespace(
            overwrite_input=False, auto_srtout=True, srtout=None
        )
        result = _resolve_srtout(args, "movie.en.vtt")
        assert result == "movie.en.synced.vtt"

    def test_resolve_srtout_srt_input(self):
        import argparse
        from ffsubsync.ffsubsync import _resolve_srtout

        args = argparse.Namespace(
            overwrite_input=False, auto_srtout=True, srtout=None
        )
        result = _resolve_srtout(args, "movie.en.srt")
        assert result == "movie.en.synced.srt"

    def test_resolve_srtout_overwrite_vtt(self):
        import argparse
        from ffsubsync.ffsubsync import _resolve_srtout

        args = argparse.Namespace(
            overwrite_input=True, auto_srtout=False, srtout=None
        )
        result = _resolve_srtout(args, "movie.vtt")
        assert result == "movie.vtt"


# -- _ref_format tests for VTT --


class TestRefFormatVTT:
    def test_ref_format_vtt(self):
        from ffsubsync.ffsubsync import _ref_format
        from ffsubsync.constants import SUBTITLE_EXTENSIONS

        assert _ref_format("reference.vtt") == "vtt"
        assert "vtt" in SUBTITLE_EXTENSIONS

    def test_vtt_in_subtitle_extensions(self):
        from ffsubsync.constants import SUBTITLE_EXTENSIONS
        assert "vtt" in SUBTITLE_EXTENSIONS
        # Existing formats still present
        assert "srt" in SUBTITLE_EXTENSIONS
        assert "ass" in SUBTITLE_EXTENSIONS
        assert "ssa" in SUBTITLE_EXTENSIONS
        assert "sub" in SUBTITLE_EXTENSIONS
