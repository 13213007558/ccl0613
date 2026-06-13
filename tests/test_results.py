# -*- coding: utf-8 -*-

"""Tests for filename-template support in matchering.results.Result."""

import os

import pytest

from matchering.results import (
    Result,
    pcm16,
    pcm24,
    _sanitize_component,
    _collapse_duplicate_ext,
)
from matchering.utils import get_temp_folder


# --- Backwards compatibility: explicit file paths -------------------------


def test_explicit_file_preserved():
    result = Result("my_song.wav", "PCM_16")
    assert result.file == "my_song.wav"
    assert result.filename_template is None
    # resolve_file ignores target/reference for explicit-file results
    assert result.resolve_file("whatever.wav", "other.wav") == "my_song.wav"
    assert result.resolve_file() == "my_song.wav"


def test_pcm_shortcuts_still_work():
    assert pcm16("a.wav").file == "a.wav"
    assert pcm16("a.wav").subtype == "PCM_16"
    assert pcm24("b.wav").subtype == "PCM_24"


def test_advanced_explicit_result_still_works():
    result = Result("custom.flac", subtype="PCM_24", use_limiter=False, normalize=False)
    assert result.file == "custom.flac"
    assert result.use_limiter is False
    assert result.normalize is False


# --- Template substitution -------------------------------------------------


def test_template_substitutes_target_and_reference():
    result = Result(
        filename_template="{target}_vs_{reference}_master.wav", subtype="PCM_16"
    )
    resolved = result.resolve_file("/music/My Song.wav", "/refs/Some Ref.flac")
    assert resolved == "My Song_vs_Some Ref_master.wav"


def test_template_uses_result_attributes():
    result = Result(filename_template="{target}_{subtype}.wav", subtype="PCM_24")
    assert result.resolve_file("/m/song.wav", "/r/ref.wav") == "song_PCM_24.wav"


def test_template_with_boolean_attributes():
    result = Result(
        filename_template="{target}_lim{use_limiter}.wav",
        subtype="PCM_16",
        use_limiter=False,
    )
    assert result.resolve_file("song.wav", "ref.wav") == "song_limFalse.wav"


def test_template_with_directory_prefix():
    result = Result(filename_template="mastered/{target}.wav", subtype="PCM_16")
    assert result.resolve_file("album/track 01.wav", "ref.wav") == (
        "mastered/track 01.wav"
    )


# --- Filenames with spaces -------------------------------------------------


def test_spaces_are_preserved():
    result = Result(filename_template="{target}.wav", subtype="PCM_16")
    assert result.resolve_file("/a/b/A Long  Title.wav", "ref.wav") == (
        "A Long  Title.wav"
    )


# --- Path safety -----------------------------------------------------------


def test_template_strips_relative_traversal():
    result = Result(filename_template="out/{target}_{reference}.wav", subtype="PCM_16")
    resolved = result.resolve_file("../../etc/passwd", "../../../secret.wav")
    assert resolved == "out/passwd_secret.wav"
    assert ".." not in resolved
    assert not resolved.startswith("/")


def test_template_strips_absolute_paths():
    result = Result(filename_template="out/{target}.wav", subtype="PCM_16")
    resolved = result.resolve_file("/etc/passwd", "ref.wav")
    assert resolved == "out/passwd.wav"


def test_sanitize_component_uses_stem_only():
    assert _sanitize_component("/a/b/My Track.wav") == "My Track"
    assert _sanitize_component("song.flac") == "song"


def test_sanitize_component_neutralizes_dangerous_input():
    assert _sanitize_component("../../x.wav") == "x"
    assert ".." not in _sanitize_component("..\\..\\evil.wav")
    assert _sanitize_component("ab\x00cd.wav") == "abcd"
    assert _sanitize_component(".hidden.wav") == "hidden"


# --- Duplicate extensions --------------------------------------------------


def test_collapse_duplicate_extension():
    assert _collapse_duplicate_ext("a.wav.wav") == "a.wav"
    assert _collapse_duplicate_ext("a.wav.wav.wav") == "a.wav"
    assert _collapse_duplicate_ext("dir/song.WAV.wav") == "dir/song.wav"


def test_collapse_leaves_distinct_extensions_untouched():
    assert _collapse_duplicate_ext("a.flac") == "a.flac"
    assert _collapse_duplicate_ext("a.tar.gz") == "a.tar.gz"


def test_template_collapses_duplicate_extension_on_resolve():
    # An author typo (double extension) is cleaned up.
    result = Result(filename_template="{target}.wav.wav", subtype="PCM_16")
    assert result.resolve_file("song.wav", "ref.wav") == "song.wav"


def test_stem_prevents_duplicate_source_extension():
    # {target} carries no extension, so a single template extension wins.
    result = Result(filename_template="{target}.wav", subtype="PCM_16")
    assert result.resolve_file("song.wav", "ref.wav") == "song.wav"


# --- Construction-time validation -----------------------------------------


def test_template_without_extension_raises():
    with pytest.raises(ValueError):
        Result(filename_template="{target}_master", subtype="PCM_16")


def test_template_with_placeholder_extension_raises():
    with pytest.raises(ValueError):
        Result(filename_template="{target}.{fmt}", subtype="PCM_16")


def test_template_with_unsupported_format_raises():
    with pytest.raises(TypeError):
        Result(filename_template="{target}.xyz", subtype="PCM_16")


def test_template_with_bad_subtype_raises():
    with pytest.raises(TypeError):
        Result(filename_template="{target}.wav", subtype="NOPE")


def test_requires_exactly_one_source():
    with pytest.raises(ValueError):
        Result(subtype="PCM_16")  # neither file nor template
    with pytest.raises(ValueError):
        Result("a.wav", subtype="PCM_16", filename_template="{target}.wav")  # both


def test_subtype_is_required():
    with pytest.raises(TypeError):
        Result("a.wav")


# --- Resolve-time validation ----------------------------------------------


def test_unknown_placeholder_raises_on_resolve():
    result = Result(filename_template="{album}.wav", subtype="PCM_16")
    with pytest.raises(KeyError) as excinfo:
        result.resolve_file("song.wav", "ref.wav")
    assert "available placeholders" in str(excinfo.value)


# --- Temp-folder selection -------------------------------------------------


def test_get_temp_folder_with_explicit_file():
    assert get_temp_folder([pcm16("/tmp/a.wav")]) == "/tmp"


def test_get_temp_folder_with_template():
    folder = get_temp_folder(
        [Result(filename_template="out/{target}.wav", subtype="PCM_16")]
    )
    assert os.path.isabs(folder)
    assert folder.endswith("out")
