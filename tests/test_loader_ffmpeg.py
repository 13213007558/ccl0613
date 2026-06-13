# -*- coding: utf-8 -*-

"""Tests for the configurable FFmpeg decoding fallback in ``matchering.loader``.

None of these tests require a real FFmpeg binary or real audio files:
``subprocess`` and ``soundfile`` are patched so the loading logic, command
construction and error behavior can be verified in isolation.
"""

import subprocess
from unittest import mock

import numpy as np
import pytest

import matchering as mg
from matchering import loader
from matchering.defaults import FFmpegConfig
from matchering.log import ModuleError


# A fake ``soundfile.read`` result: (samples, sample_rate).
FAKE_AUDIO = (np.zeros((16, 2), dtype="float32"), 44100)


def _read_fail_then_audio():
    """Return an ``sf.read`` side effect that mimics the fallback scenario.

    The first call (reading the original lossy file) fails with an
    "unknown format" error, triggering the FFmpeg fallback. The second call
    (reading the decoded temporary file) returns fake audio.
    """
    state = {"calls": 0}

    def side_effect(*args, **kwargs):
        state["calls"] += 1
        if state["calls"] == 1:
            raise RuntimeError("Error opening 'x': Format not recognised.")
        return FAKE_AUDIO

    return side_effect


# --------------------------------------------------------------------------- #
# Command builder (pure, never spawns ffmpeg)
# --------------------------------------------------------------------------- #


def test_command_default_matches_historical():
    # The default configuration must reproduce the original fixed command.
    command = loader._ffmpeg_command(FFmpegConfig(), "in.mp3", "out.wav")
    assert command == ["ffmpeg", "-i", "in.mp3", "out.wav"]


def test_command_custom_executable():
    cfg = FFmpegConfig(executable="/opt/ffmpeg/bin/ffmpeg")
    command = loader._ffmpeg_command(cfg, "in.mp3", "out.wav")
    assert command == ["/opt/ffmpeg/bin/ffmpeg", "-i", "in.mp3", "out.wav"]


def test_command_output_codec():
    cfg = FFmpegConfig(output_codec="pcm_s24le")
    command = loader._ffmpeg_command(cfg, "in.mp3", "out.wav")
    assert command == ["ffmpeg", "-i", "in.mp3", "-c:a", "pcm_s24le", "out.wav"]


def test_command_additional_arguments():
    cfg = FFmpegConfig(additional_arguments=["-ar", "44100", "-ac", "2"])
    command = loader._ffmpeg_command(cfg, "in.mp3", "out.wav")
    assert command == [
        "ffmpeg",
        "-i",
        "in.mp3",
        "-ar",
        "44100",
        "-ac",
        "2",
        "out.wav",
    ]
    # The output file is always the last argument.
    assert command[-1] == "out.wav"


def test_command_codec_then_additional_order():
    cfg = FFmpegConfig(output_codec="pcm_f32le", additional_arguments=["-ar", "48000"])
    command = loader._ffmpeg_command(cfg, "i", "o")
    assert command == ["ffmpeg", "-i", "i", "-c:a", "pcm_f32le", "-ar", "48000", "o"]


# --------------------------------------------------------------------------- #
# FFmpegConfig validation
# --------------------------------------------------------------------------- #


def test_config_defaults():
    cfg = FFmpegConfig()
    assert cfg.executable == "ffmpeg"
    assert cfg.output_extension == "wav"
    assert cfg.output_codec is None
    assert cfg.additional_arguments is None


def test_config_extension_strips_leading_dot():
    assert FFmpegConfig(output_extension=".flac").output_extension == "flac"


def test_config_additional_arguments_tuple_is_normalized():
    cfg = FFmpegConfig(additional_arguments=("-ar", "44100"))
    assert cfg.additional_arguments == ["-ar", "44100"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"executable": ""},
        {"executable": 123},
        {"output_extension": ""},
        {"output_extension": "."},
        {"output_codec": ""},
        {"output_codec": 5},
        {"additional_arguments": "not-a-list"},
        {"additional_arguments": ["-ar", 44100]},
    ],
)
def test_config_invalid_values_raise(kwargs):
    with pytest.raises(AssertionError):
        FFmpegConfig(**kwargs)


# --------------------------------------------------------------------------- #
# Config wiring
# --------------------------------------------------------------------------- #


def test_config_has_default_ffmpeg():
    assert isinstance(mg.Config().ffmpeg, FFmpegConfig)


def test_config_accepts_custom_ffmpeg():
    cfg = mg.Config(ffmpeg=FFmpegConfig(output_codec="pcm_s24le"))
    assert cfg.ffmpeg.output_codec == "pcm_s24le"


def test_config_rejects_non_ffmpegconfig():
    with pytest.raises(AssertionError):
        mg.Config(ffmpeg="nope")


def test_ffmpegconfig_is_exported():
    assert mg.FFmpegConfig is FFmpegConfig


# --------------------------------------------------------------------------- #
# Loading paths (patched, no real ffmpeg)
# --------------------------------------------------------------------------- #


def test_soundfile_first_does_not_call_ffmpeg(tmp_path):
    # When SoundFile can read the file, FFmpeg must not be invoked at all.
    with mock.patch.object(
        loader.sf, "read", return_value=FAKE_AUDIO
    ) as m_read, mock.patch.object(loader.subprocess, "check_call") as m_call:
        _, sample_rate = loader.load("ok.wav", "target", str(tmp_path))

    assert sample_rate == 44100
    assert m_read.call_count == 1
    m_call.assert_not_called()


def test_fallback_uses_configured_strategy(tmp_path):
    cfg = FFmpegConfig(
        executable="myffmpeg",
        output_extension="flac",
        output_codec="pcm_s24le",
    )
    captured = {}

    def fake_check_call(command, **kwargs):
        captured["command"] = command
        return 0

    with mock.patch.object(
        loader.subprocess, "check_call", side_effect=fake_check_call
    ), mock.patch.object(
        loader.sf, "read", side_effect=_read_fail_then_audio()
    ), mock.patch.object(
        loader.os, "remove"
    ) as m_remove:
        _, sample_rate = loader.load("song.mp3", "reference", str(tmp_path), cfg)

    assert sample_rate == 44100
    command = captured["command"]
    assert command[0] == "myffmpeg"
    assert command[1:3] == ["-i", "song.mp3"]
    assert command[3:5] == ["-c:a", "pcm_s24le"]
    # The decoded temp file uses the configured extension and is the last arg.
    assert command[-1].endswith(".flac")
    m_remove.assert_called_once()


def test_fallback_default_command(tmp_path):
    captured = {}

    def fake_check_call(command, **kwargs):
        captured["command"] = command
        return 0

    with mock.patch.object(
        loader.subprocess, "check_call", side_effect=fake_check_call
    ), mock.patch.object(
        loader.sf, "read", side_effect=_read_fail_then_audio()
    ), mock.patch.object(
        loader.os, "remove"
    ):
        loader.load("song.mp3", "target", str(tmp_path))

    command = captured["command"]
    assert command[:3] == ["ffmpeg", "-i", "song.mp3"]
    assert command[-1].endswith(".wav")
    assert "-c:a" not in command  # default config adds no explicit codec


# --------------------------------------------------------------------------- #
# Error behavior is preserved
# --------------------------------------------------------------------------- #


def test_missing_ffmpeg_raises_target_loading(tmp_path):
    # FFmpeg binary not found -> FileNotFoundError -> ModuleError (target).
    with mock.patch.object(
        loader.sf, "read", side_effect=RuntimeError("Format not recognised")
    ), mock.patch.object(
        loader.subprocess, "check_call", side_effect=FileNotFoundError()
    ):
        with pytest.raises(ModuleError):
            loader.load("song.mp3", "target", str(tmp_path))


def test_missing_ffmpeg_raises_reference_loading(tmp_path):
    with mock.patch.object(
        loader.sf, "read", side_effect=RuntimeError("unknown format")
    ), mock.patch.object(
        loader.subprocess, "check_call", side_effect=FileNotFoundError()
    ):
        with pytest.raises(ModuleError):
            loader.load("song.mp3", "reference", str(tmp_path))


def test_ffmpeg_conversion_failure_raises(tmp_path):
    # FFmpeg present but cannot convert -> CalledProcessError -> ModuleError.
    with mock.patch.object(
        loader.sf, "read", side_effect=RuntimeError("Format not recognised")
    ), mock.patch.object(
        loader.subprocess,
        "check_call",
        side_effect=subprocess.CalledProcessError(1, "ffmpeg"),
    ):
        with pytest.raises(ModuleError):
            loader.load("song.mp3", "target", str(tmp_path))


def test_non_format_runtime_error_is_not_swallowed(tmp_path):
    # A RuntimeError unrelated to format must not trigger the ffmpeg fallback;
    # loading simply fails and raises ModuleError (sound stays None).
    with mock.patch.object(
        loader.sf, "read", side_effect=RuntimeError("some other libsndfile error")
    ), mock.patch.object(loader.subprocess, "check_call") as m_call:
        with pytest.raises(ModuleError):
            loader.load("song.wav", "target", str(tmp_path))
    m_call.assert_not_called()
