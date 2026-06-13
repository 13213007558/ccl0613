# -*- coding: utf-8 -*-
import itertools
from io import BytesIO
from datetime import timedelta

import pytest
import numpy as np
import srt

from ffsubsync.ffsubsync import make_parser
from ffsubsync.generic_subtitles import GenericSubtitle, GenericSubtitlesFile
from ffsubsync.sklearn_shim import make_pipeline
from ffsubsync.speech_transformers import SubtitleSpeechTransformer
from ffsubsync.subtitle_parser import GenericSubtitleParser
from ffsubsync.subtitle_transformers import SubtitleMerger, SubtitleShifter

fake_srt = b"""1
00:00:00,178 --> 00:00:01,1416
<i>Previously on "Your favorite TV show..."</i>

2
00:00:01,1828 --> 00:00:04,549
Oh hi, Mark.

3
00:00:04,653 --> 00:00:03,3062
You are tearing me apart, Lisa!
"""

# Occasionally some srt files have timestamps whose 'milliseconds'
# field has more than 3 digits... Ideally we should test that these
# are handled properly with dedicated tests, but in the interest of
# development speed I've opted to sprinkle in a few >3 digit
# millisecond fields into the dummy string above in order to exercise
# this case integration-test style in the below unit tests.


@pytest.mark.parametrize("start_seconds", [0, 2, 4, 6])
def test_start_seconds(start_seconds):
    parser_zero = GenericSubtitleParser(start_seconds=0)
    parser_zero.fit(BytesIO(fake_srt))
    parser = GenericSubtitleParser(start_seconds=start_seconds)
    parser.fit(BytesIO(fake_srt))
    expected = [
        sub
        for sub in parser_zero.subs_
        if sub.start >= timedelta(seconds=start_seconds)
    ]
    assert all(esub == psub for esub, psub in zip(expected, parser.subs_))


@pytest.mark.parametrize("max_seconds", [1, 1.5, 2.0, 2.5])
def test_max_seconds(max_seconds):
    parser = GenericSubtitleParser(max_subtitle_seconds=max_seconds)
    parser.fit(BytesIO(fake_srt))
    assert max(sub.end - sub.start for sub in parser.subs_) <= timedelta(
        seconds=max_seconds
    )


@pytest.mark.parametrize("encoding", ["utf-8", "ascii", "latin-1"])
def test_same_encoding(encoding):
    parser = GenericSubtitleParser(encoding=encoding)
    offseter = SubtitleShifter(1)
    pipe = make_pipeline(parser, offseter)
    pipe.fit(BytesIO(fake_srt))
    assert parser.subs_._encoding == encoding
    assert offseter.subs_._encoding == parser.subs_._encoding
    assert offseter.subs_.set_encoding("same")._encoding == encoding
    assert offseter.subs_.set_encoding("utf-8")._encoding == "utf-8"


@pytest.mark.parametrize("offset", [1, 1.5, -2.3])
def test_offset(offset):
    parser = GenericSubtitleParser()
    offseter = SubtitleShifter(offset)
    pipe = make_pipeline(parser, offseter)
    pipe.fit(BytesIO(fake_srt))
    for sub_orig, sub_offset in zip(parser.subs_, offseter.subs_):
        assert (
            abs(
                sub_offset.start.total_seconds()
                - sub_orig.start.total_seconds()
                - offset
            )
            < 1e-6
        )
        assert (
            abs(sub_offset.end.total_seconds() - sub_orig.end.total_seconds() - offset)
            < 1e-6
        )


@pytest.mark.parametrize(
    "sample_rate,start_seconds", itertools.product([10, 20, 100, 300], [0, 2, 4, 6])
)
def test_speech_extraction(sample_rate, start_seconds):
    parser = GenericSubtitleParser(start_seconds=start_seconds)
    extractor = SubtitleSpeechTransformer(
        sample_rate=sample_rate, start_seconds=start_seconds
    )
    pipe = make_pipeline(parser, extractor)
    bitstring = pipe.fit_transform(BytesIO(fake_srt)).astype(bool)
    bitstring_shifted_left = np.append(bitstring[1:], [False])
    bitstring_shifted_right = np.append([False], bitstring[:-1])
    bitstring_cumsum = np.cumsum(bitstring)
    consec_ones_end_pos = np.nonzero(
        bitstring_cumsum
        * (bitstring ^ bitstring_shifted_left)
        * (bitstring_cumsum != np.cumsum(bitstring_shifted_right))
    )[0]
    prev = 0
    for pos, sub in zip(consec_ones_end_pos, parser.subs_):
        start = int(round(sub.start.total_seconds() * sample_rate))
        duration = sub.end.total_seconds() - sub.start.total_seconds()
        stop = start + int(round(duration * sample_rate))
        assert bitstring_cumsum[pos] - prev == stop - start
        prev = bitstring_cumsum[pos]


def test_max_time_found():
    parser = GenericSubtitleParser()
    extractor = SubtitleSpeechTransformer(sample_rate=100)
    pipe = make_pipeline(parser, extractor)
    pipe.fit(BytesIO(fake_srt))
    assert extractor.max_time_ == 6.062


# ---------------------------------------------------------------------------
# Tests for the --merge-with-reference ordering option (SubtitleMerger.first)
# ---------------------------------------------------------------------------

# Inputs use *corresponding* reference/output entries (the realistic bilingual
# case where the output is a synced version of the reference), so no content is
# dropped by the nearest-neighbor merge.
IDENTICAL_REF = [(1, 2, "R1"), (5, 6, "R2")]
IDENTICAL_OUT = [(1, 2, "O1"), (5, 6, "O2")]

# Output shifted slightly later than the reference: timestamps are very close
# but not equal.
CLOSE_REF = [(1.0, 2.0, "R1"), (5.0, 6.0, "R2"), (9.0, 10.0, "R3")]
CLOSE_OUT = [(1.05, 2.05, "O1"), (5.05, 6.05, "O2"), (9.05, 10.05, "O3")]


def _make_subs(entries):
    subs = []
    for i, (start, end, content) in enumerate(entries, start=1):
        inner = srt.Subtitle(
            index=i,
            start=timedelta(seconds=start),
            end=timedelta(seconds=end),
            content=content,
        )
        subs.append(
            GenericSubtitle(
                timedelta(seconds=start), timedelta(seconds=end), inner
            )
        )
    return GenericSubtitlesFile(subs, sub_format="srt", encoding="utf-8")


def _merge(reference, output, first="reference"):
    merger = SubtitleMerger(reference, first=first)
    merger.fit(output)
    return merger.transform()


def _entries(gsf):
    return [
        (
            round(sub.start.total_seconds(), 6),
            round(sub.end.total_seconds(), 6),
            sub.content.split("\n"),
        )
        for sub in gsf
    ]


def _line_sets(gsf):
    return [frozenset(sub.content.split("\n")) for sub in gsf]


def _all_lines(gsf):
    lines = set()
    for sub in gsf:
        lines.update(sub.content.split("\n"))
    return lines


def test_merge_default_is_reference_first():
    # No `first` argument should keep the historical behavior: reference on top.
    reference = _make_subs(IDENTICAL_REF)
    output = _make_subs(IDENTICAL_OUT)
    default = SubtitleMerger(reference)
    default.fit(output)
    explicit = _merge(reference, output, first="reference")
    assert _entries(default.transform()) == _entries(explicit)
    assert [sub.content for sub in default.transform()] == ["R1\nO1", "R2\nO2"]


def test_merge_order_flips_top_bottom():
    reference = _make_subs(IDENTICAL_REF)
    output = _make_subs(IDENTICAL_OUT)
    ref_first = [sub.content for sub in _merge(reference, output, "reference")]
    out_first = [sub.content for sub in _merge(reference, output, "output")]
    assert ref_first == ["R1\nO1", "R2\nO2"]
    assert out_first == ["O1\nR1", "O2\nR2"]


@pytest.mark.parametrize(
    "ref_entries,out_entries",
    [(IDENTICAL_REF, IDENTICAL_OUT), (CLOSE_REF, CLOSE_OUT)],
)
def test_merge_order_is_grouping_stable(ref_entries, out_entries):
    # Switching the order must NOT change how subtitles are grouped together;
    # it may only flip the top/bottom line within each merged entry.
    reference = _make_subs(ref_entries)
    output = _make_subs(out_entries)
    ref_first = _merge(reference, output, "reference")
    out_first = _merge(reference, output, "output")

    # Same number of resulting entries regardless of order.
    assert len(ref_first) == len(out_first)

    # Each entry groups the same subtitles (order within the entry aside).
    assert _line_sets(ref_first) == _line_sets(out_first)

    # Within each merged entry the lines are reversed; single-line (unmerged)
    # entries are identical across orders.
    for a, b in zip(ref_first, out_first):
        a_lines = a.content.split("\n")
        b_lines = b.content.split("\n")
        if len(a_lines) > 1:
            assert b_lines == list(reversed(a_lines))
        else:
            assert a_lines == b_lines


@pytest.mark.parametrize(
    "ref_entries,out_entries",
    [(IDENTICAL_REF, IDENTICAL_OUT), (CLOSE_REF, CLOSE_OUT)],
)
def test_merge_preserves_all_content(ref_entries, out_entries):
    reference = _make_subs(ref_entries)
    output = _make_subs(out_entries)
    expected = {c for _, _, c in ref_entries} | {c for _, _, c in out_entries}
    for first in ("reference", "output"):
        merged = _merge(reference, output, first)
        assert _all_lines(merged) == expected


def test_merge_entry_inherits_top_timestamps():
    # A merged entry takes the timestamps of whichever subtitle is on top.
    reference = _make_subs(CLOSE_REF)
    output = _make_subs(CLOSE_OUT)

    ref_first = _merge(reference, output, "reference")
    out_first = _merge(reference, output, "output")

    # The first entry is a genuine merge (R1 + O1) in both orderings.
    assert ref_first[0].content == "R1\nO1"
    assert ref_first[0].start == timedelta(seconds=1.0)  # reference timestamp
    assert out_first[0].content == "O1\nR1"
    assert out_first[0].start == timedelta(seconds=1.05)  # output timestamp


@pytest.mark.parametrize(
    "ref_entries,out_entries,first",
    [
        (IDENTICAL_REF, IDENTICAL_OUT, "reference"),
        (IDENTICAL_REF, IDENTICAL_OUT, "output"),
        (CLOSE_REF, CLOSE_OUT, "reference"),
        (CLOSE_REF, CLOSE_OUT, "output"),
    ],
)
def test_merge_is_deterministic(ref_entries, out_entries, first):
    reference = _make_subs(ref_entries)
    output = _make_subs(out_entries)
    first_run = _entries(_merge(reference, output, first))
    second_run = _entries(_merge(reference, output, first))
    assert first_run == second_run


def test_merge_order_cli_arg():
    parser = make_parser()
    assert parser.parse_args(["ref.srt"]).merge_reference_order == "reference"
    assert (
        parser.parse_args(
            ["ref.srt", "--merge-reference-order", "output"]
        ).merge_reference_order
        == "output"
    )
    # alias
    assert (
        parser.parse_args(
            ["ref.srt", "--merge-order", "output"]
        ).merge_reference_order
        == "output"
    )
    with pytest.raises(SystemExit):
        parser.parse_args(["ref.srt", "--merge-reference-order", "bogus"])
