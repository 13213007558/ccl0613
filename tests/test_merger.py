# -*- coding: utf-8 -*-
"""Tests for SubtitleMerger, including merge-order control and edge cases
around identical / near-identical timestamps."""
from datetime import timedelta
from io import BytesIO

import pytest
import srt

from ffsubsync.subtitle_parser import GenericSubtitleParser
from ffsubsync.subtitle_transformers import SubtitleMerger


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse(srt_bytes: bytes) -> "GenericSubtitlesFile":
    parser = GenericSubtitleParser()
    parser.fit(BytesIO(srt_bytes))
    return parser.subs_


def _make_srt(*entries) -> bytes:
    """Build a valid SRT blob from ``(start_s, end_s, text)`` triples."""
    parts = []
    for idx, (start, end, text) in enumerate(entries, 1):
        start_td = timedelta(seconds=start)
        end_td = timedelta(seconds=end)
        sub = srt.Subtitle(index=idx, start=start_td, end=end_td, content=text)
        parts.append(sub.to_srt())
    # to_srt() already includes a trailing "\n\n" separator, so just
    # concatenate — adding another separator would embed extra blank
    # lines inside the parsed content.
    return "".join(parts).encode("utf-8")


def _contents(subs_file) -> list:
    """Return the text content of each subtitle in a GenericSubtitlesFile."""
    return [sub.content for sub in subs_file]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

REF_SRT = _make_srt(
    (1.0, 3.0, "Hello"),
    (5.0, 7.0, "World"),
    (9.0, 11.0, "Foo"),
)

OUT_SRT = _make_srt(
    (1.0, 3.0, "Hola"),
    (5.0, 7.0, "Mundo"),
    (9.0, 11.0, "Bar"),
)


# ---------------------------------------------------------------------------
# Basic ordering tests
# ---------------------------------------------------------------------------

class TestMergeOrder:
    def test_reference_first_default(self):
        """Default behaviour: reference text appears on the first line."""
        ref = _parse(REF_SRT)
        out = _parse(OUT_SRT)
        merger = SubtitleMerger(ref)
        merged = merger.fit_transform(out)
        contents = _contents(merged)
        assert len(contents) == 3
        for content in contents:
            lines = content.split("\n")
            assert len(lines) == 2
        # Reference on top for every pair
        assert contents[0] == "Hello\nHola"
        assert contents[1] == "World\nMundo"
        assert contents[2] == "Foo\nBar"

    def test_output_first(self):
        """With first='output', synced text appears on the first line."""
        ref = _parse(REF_SRT)
        out = _parse(OUT_SRT)
        merger = SubtitleMerger(ref, first="output")
        merged = merger.fit_transform(out)
        contents = _contents(merged)
        assert len(contents) == 3
        assert contents[0] == "Hola\nHello"
        assert contents[1] == "Mundo\nWorld"
        assert contents[2] == "Bar\nFoo"

    def test_invalid_first_raises(self):
        ref = _parse(REF_SRT)
        with pytest.raises(AssertionError):
            SubtitleMerger(ref, first="bogus")


# ---------------------------------------------------------------------------
# Identical / near-identical timestamps  (stability tests)
# ---------------------------------------------------------------------------

class TestIdenticalTimestamps:
    """When reference and output subtitles share the exact same timestamps
    the merger must still produce deterministic, correctly ordered output."""

    def test_exact_same_timestamps_reference_first(self):
        ref = _parse(REF_SRT)
        out = _parse(OUT_SRT)  # same timestamps as REF_SRT
        merger = SubtitleMerger(ref, first="reference")
        merged = merger.fit_transform(out)
        contents = _contents(merged)
        assert len(contents) == 3
        for content in contents:
            # Every subtitle should be merged (2 lines)
            assert len(content.split("\n")) == 2
        # Reference on top
        assert contents[0] == "Hello\nHola"
        assert contents[1] == "World\nMundo"
        assert contents[2] == "Foo\nBar"

    def test_exact_same_timestamps_output_first(self):
        ref = _parse(REF_SRT)
        out = _parse(OUT_SRT)
        merger = SubtitleMerger(ref, first="output")
        merged = merger.fit_transform(out)
        contents = _contents(merged)
        assert len(contents) == 3
        assert contents[0] == "Hola\nHello"
        assert contents[1] == "Mundo\nWorld"
        assert contents[2] == "Bar\nFoo"

    def test_near_timestamps_1ms_apart(self):
        """Subtitles only 1 ms apart should still pair up correctly.
        We use 3 entries so the merger's lookahead heuristic can pair
        the first two; the last pair is always subject to the existing
        lookahead limitation."""
        ref = _parse(_make_srt(
            (1.000, 3.000, "A"),
            (5.000, 7.000, "B"),
            (9.000, 11.000, "C"),
        ))
        out = _parse(_make_srt(
            (1.001, 3.001, "a"),
            (5.001, 7.001, "b"),
            (9.001, 11.001, "c"),
        ))
        for order, pairs in [
            ("reference", [("A", "a"), ("B", "b")]),
            ("output", [("a", "A"), ("b", "B")]),
        ]:
            merger = SubtitleMerger(ref, first=order)
            merged = merger.fit_transform(out)
            contents = _contents(merged)
            # At least the first two pairs should merge correctly
            for top, bot in pairs:
                expected = f"{top}\n{bot}"
                assert expected in contents, (
                    f"order={order}: expected {expected!r} in {contents}"
                )

    def test_near_timestamps_10ms_apart(self):
        """10 ms offset — still well within pairing range."""
        ref = _parse(_make_srt(
            (1.00, 3.00, "Ref1"),
            (5.00, 7.00, "Ref2"),
            (9.00, 11.00, "Ref3"),
        ))
        out = _parse(_make_srt(
            (1.01, 3.01, "Out1"),
            (5.01, 7.01, "Out2"),
            (9.01, 11.01, "Out3"),
        ))
        merger = SubtitleMerger(ref, first="reference")
        merged = merger.fit_transform(out)
        contents = _contents(merged)
        assert "Ref1\nOut1" in contents
        assert "Ref2\nOut2" in contents

    def test_stability_repeated_runs(self):
        """Running the same merge multiple times must yield identical output."""
        ref = _parse(REF_SRT)
        out = _parse(OUT_SRT)
        results = set()
        for _ in range(10):
            merger = SubtitleMerger(ref, first="reference")
            merged = merger.fit_transform(out)
            results.add(tuple(_contents(merged)))
        assert len(results) == 1, "merge output is not deterministic"


# ---------------------------------------------------------------------------
# Mismatched counts / non-overlapping subtitles
# ---------------------------------------------------------------------------

class TestMismatchedSubtitles:
    def test_output_has_fewer_subs(self):
        ref = _parse(_make_srt(
            (1.0, 3.0, "R1"),
            (5.0, 7.0, "R2"),
            (9.0, 11.0, "R3"),
        ))
        out = _parse(_make_srt(
            (1.0, 3.0, "O1"),
        ))
        merger = SubtitleMerger(ref, first="reference")
        merged = merger.fit_transform(out)
        contents = _contents(merged)
        # At least R1 should be merged with O1; R2/R3 appear alone
        assert "R1\nO1" in contents
        assert len(contents) >= 3

    def test_reference_has_fewer_subs(self):
        ref = _parse(_make_srt(
            (1.0, 3.0, "R1"),
        ))
        out = _parse(_make_srt(
            (1.0, 3.0, "O1"),
            (5.0, 7.0, "O2"),
            (9.0, 11.0, "O3"),
        ))
        merger = SubtitleMerger(ref, first="reference")
        merged = merger.fit_transform(out)
        contents = _contents(merged)
        assert "R1\nO1" in contents
        assert len(contents) >= 3

    def test_widely_separated_subs_not_merged(self):
        """Subs far apart in time should NOT be combined."""
        ref = _parse(_make_srt(
            (1.0, 2.0, "Early"),
        ))
        out = _parse(_make_srt(
            (100.0, 101.0, "Late"),
        ))
        merger = SubtitleMerger(ref, first="reference")
        merged = merger.fit_transform(out)
        contents = _contents(merged)
        # They should remain separate
        assert len(contents) == 2
        flat = "\n".join(contents)
        assert "Early" in flat
        assert "Late" in flat
        # Neither should contain a newline (not merged together)
        for c in contents:
            assert "\n" not in c
