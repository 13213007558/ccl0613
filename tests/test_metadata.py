# -*- coding: utf-8 -*-
import re
from datetime import timedelta

import numpy as np
import pytest
import srt

from ffsubsync.constants import SAMPLE_RATE
from ffsubsync.generic_subtitles import GenericSubtitle
from ffsubsync.speech_transformers import (
    SubtitleSpeechTransformer,
    _compile_non_dialogue_patterns,
    _is_metadata,
)


@pytest.mark.parametrize(
    "content",
    [
        "[music]",
        "(applause)",
        "{laughter}",
        "（音乐）",  # full-width brackets
        "【掌声】",
        "「効果音」",
        "♪",
        "♪♪",
        "♪ ♫ ♬",
        "<i>[music]</i>",  # cue wrapped in markup
        "<font color='#fff'>(applause)</font>",
        "<i></i>",  # markup with no text
        "   ",  # whitespace only
        "",
    ],
)
def test_is_metadata_detects_non_dialogue(content):
    assert _is_metadata(content, False) is True


@pytest.mark.parametrize(
    "content",
    [
        "John: hello there",
        "<i>Hello?</i>",  # markup-wrapped dialogue must NOT be metadata
        "♪ We are the champions ♪",  # lyrics with words are kept
        "[door creaks] and he walks in",  # bracketed aside + real dialogue
        "(5 > 3) is true",
    ],
)
def test_is_metadata_keeps_dialogue(content):
    assert _is_metadata(content, False) is False


@pytest.mark.parametrize(
    "content",
    ["this is in english", "Bob - Alice"],
)
def test_is_metadata_boundary_only_heuristics(content):
    # "english" / " - " are only treated as metadata at the very start or end
    assert _is_metadata(content, True) is True
    assert _is_metadata(content, False) is False


def _generic_sub(start, end, content):
    inner = srt.Subtitle(
        index=1,
        start=timedelta(seconds=start),
        end=timedelta(seconds=end),
        content=content,
    )
    return GenericSubtitle(timedelta(seconds=start), timedelta(seconds=end), inner)


def test_non_dialogue_line_contributes_no_speech_but_is_not_dropped():
    subs = [
        _generic_sub(0, 1, "♪ ♫"),  # cue: should be zeroed in the signal
        _generic_sub(1, 2, "Hello there"),  # dialogue: should be speech
    ]
    transformer = SubtitleSpeechTransformer(sample_rate=SAMPLE_RATE).fit(subs)
    speech = transformer.subtitle_speech_results_
    # the cue's frames are non-speech; the dialogue's frames are speech
    assert not np.any(speech[: SAMPLE_RATE])
    assert np.all(speech[SAMPLE_RATE : 2 * SAMPLE_RATE] > 0)
    # the transformer never drops subtitles; it only affects the speech signal
    assert len(subs) == 2


# --- user-configurable non-dialogue cue patterns (--non-dialogue-patterns) -----


@pytest.mark.parametrize(
    "content,patterns,expected",
    [
        # whole-line cue words in non-Latin scripts -> metadata
        ("музыка", [r"музыка"], True),  # Cyrillic
        ("音楽", [r"音楽"], True),  # CJK
        ("ナレーション：はじまります", [r"ナレーション：.*"], True),  # JP narration label
        ("SPRECHER: Guten Tag", [r"SPRECHER:.*"], True),  # German speaker label
        ("음악", [r"음악"], True),  # Hangul
        # any pattern in the list may match
        ("음악", [r"foo", r"음악"], True),
        # already-compiled patterns are accepted alongside strings
        ("음악", [re.compile(r"음악")], True),
        # FALSE-KILL GUARD: fullmatch, not search -- a cue word *inside* real
        # dialogue must stay dialogue
        ("это музыка играет", [r"музыка"], False),
        ("今日は音楽を聴いた", [r"音楽"], False),
        ("Guten Tag", [r"SPRECHER:.*"], False),
    ],
)
def test_is_metadata_extra_patterns(content, patterns, expected):
    assert _is_metadata(content, False, extra_patterns=patterns) is expected


@pytest.mark.parametrize(
    "content,patterns,expected",
    [
        # markup is stripped *before* matching, so a wrapped cue is recognized
        ("<i>музыка</i>", [r"музыка"], True),
        ("<b>=SFX=</b>", [r"=SFX="], True),  # literal, not a built-in bracket cue
        # ...but the full-match guard still holds after stripping: a wrapped line
        # with trailing dialogue is NOT a cue
        ("<i>музыка играет</i>", [r"музыка"], False),
        ("<i>=SFX= go!</i>", [r"=SFX="], False),
    ],
)
def test_is_metadata_extra_patterns_after_markup_strip(content, patterns, expected):
    assert _is_metadata(content, False, extra_patterns=patterns) is expected


# --- user-configurable non-dialogue symbols (--non-dialogue-symbols) -----------


@pytest.mark.parametrize(
    "content,symbols,expected",
    [
        ("❉", "❉", True),  # custom symbol-only line
        ("❉ ❉ ❉", "❉", True),  # repeated + whitespace
        ("☆★", "☆★", True),  # several custom symbols
        ("♪ ❉", "❉", True),  # built-in note mixed with a custom symbol
        ("♪", "", True),  # empty extra symbols -> built-ins still apply
        # FALSE-KILL GUARD: a real word anywhere keeps the line as dialogue
        ("❉ hello ❉", "❉", False),
        ("★ нет ★", "★", False),
    ],
)
def test_is_metadata_extra_symbols(content, symbols, expected):
    assert _is_metadata(content, False, extra_symbols=symbols) is expected


def test_extra_config_does_not_turn_dialogue_into_metadata():
    # configuring extras must never reclassify ordinary dialogue as a cue
    assert (
        _is_metadata(
            "John: hello there",
            False,
            extra_symbols="❉",
            extra_patterns=[r"музыка", r"SPRECHER:.*"],
        )
        is False
    )


def test_no_extra_config_matches_builtin_behavior():
    # passing empty extras is identical to the built-in detector
    assert _is_metadata("[music]", False, extra_symbols="", extra_patterns=()) is True
    assert _is_metadata("Hello", False, extra_symbols="", extra_patterns=()) is False


# --- pattern compilation helper ------------------------------------------------


def test_compile_non_dialogue_patterns_accepts_str_and_compiled():
    compiled = _compile_non_dialogue_patterns([r"foo", re.compile(r"bar")])
    assert len(compiled) == 2
    assert all(isinstance(p, re.Pattern) for p in compiled)
    assert compiled[0].fullmatch("foo") is not None
    assert compiled[1].fullmatch("bar") is not None


def test_compile_non_dialogue_patterns_empty_returns_empty_tuple():
    assert _compile_non_dialogue_patterns(None) == ()
    assert _compile_non_dialogue_patterns([]) == ()


def test_compile_non_dialogue_patterns_raises_on_bad_regex():
    with pytest.raises(ValueError) as excinfo:
        _compile_non_dialogue_patterns(["("])  # unbalanced parenthesis
    assert "(" in str(excinfo.value)


# --- end-to-end: cue is removed from the signal but kept in the output ----------


def test_custom_pattern_line_contributes_no_speech_but_is_not_dropped():
    subs = [
        _generic_sub(0, 1, "музыка"),  # custom cue: should be zeroed in the signal
        _generic_sub(1, 2, "Hello there"),  # dialogue: should be speech
    ]
    transformer = SubtitleSpeechTransformer(
        sample_rate=SAMPLE_RATE, non_dialogue_patterns=[r"музыка"]
    ).fit(subs)
    speech = transformer.subtitle_speech_results_
    assert not np.any(speech[:SAMPLE_RATE])
    assert np.all(speech[SAMPLE_RATE : 2 * SAMPLE_RATE] > 0)
    # output is never reduced -- only the alignment signal is affected
    assert len(subs) == 2


def test_custom_symbol_line_contributes_no_speech_but_is_not_dropped():
    subs = [
        _generic_sub(0, 1, "❉ ❉"),  # custom symbol cue: zeroed in the signal
        _generic_sub(1, 2, "Hello there"),
    ]
    transformer = SubtitleSpeechTransformer(
        sample_rate=SAMPLE_RATE, non_dialogue_symbols="❉"
    ).fit(subs)
    speech = transformer.subtitle_speech_results_
    assert not np.any(speech[:SAMPLE_RATE])
    assert np.all(speech[SAMPLE_RATE : 2 * SAMPLE_RATE] > 0)
    assert len(subs) == 2


def test_dialogue_with_cue_substring_still_counts_as_speech_end_to_end():
    # the full-match guard, exercised through the transformer: a dialogue line
    # that merely contains the cue word must still contribute speech
    subs = [
        _generic_sub(0, 1, "это музыка играет"),
        _generic_sub(1, 2, "Hello there"),
    ]
    transformer = SubtitleSpeechTransformer(
        sample_rate=SAMPLE_RATE, non_dialogue_patterns=[r"музыка"]
    ).fit(subs)
    speech = transformer.subtitle_speech_results_
    assert np.all(speech[:SAMPLE_RATE] > 0)
    assert np.all(speech[SAMPLE_RATE : 2 * SAMPLE_RATE] > 0)
    assert len(subs) == 2


def test_transformer_rejects_bad_pattern():
    with pytest.raises(ValueError):
        SubtitleSpeechTransformer(
            sample_rate=SAMPLE_RATE, non_dialogue_patterns=["("]
        )
