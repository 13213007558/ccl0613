# -*- coding: utf-8 -*-

"""
Tests for the loader module — specifically the FFmpeg fallback path.
All tests mock ``subprocess`` and ``soundfile`` to avoid requiring a
real FFmpeg installation or audio files.
"""

import os
import subprocess
import tempfile

import numpy as np
import pytest

from matchering.defaults import Config, FFmpegConfig
from matchering.log.exceptions import ModuleError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fake_wav(samples: int = 44100, channels: int = 2, sample_rate: int = 44100):
    """Return a (numpy_array, sample_rate) tuple mimicking sf.read output."""
    return np.zeros((samples, channels), dtype=np.float32), sample_rate


# ---------------------------------------------------------------------------
# FFmpegConfig unit tests
# ---------------------------------------------------------------------------


class TestFFmpegConfig:
    def test_defaults(self):
        cfg = FFmpegConfig()
        assert cfg.binary == "ffmpeg"
        assert cfg.extra_args == []
        assert cfg.timeout is None
        assert cfg.output_format == "wav"

    def test_custom_values(self):
        cfg = FFmpegConfig(
            binary="/usr/local/bin/ffmpeg",
            extra_args=["-acodec", "pcm_s24le"],
            timeout=60,
            output_format="flac",
        )
        assert cfg.binary == "/usr/local/bin/ffmpeg"
        assert cfg.extra_args == ["-acodec", "pcm_s24le"]
        assert cfg.timeout == 60
        assert cfg.output_format == "flac"

    def test_empty_binary_raises(self):
        with pytest.raises(AssertionError):
            FFmpegConfig(binary="")

    def test_extra_args_not_list_raises(self):
        with pytest.raises(AssertionError):
            FFmpegConfig(extra_args="-v quiet")

    def test_extra_args_non_str_element_raises(self):
        with pytest.raises(AssertionError):
            FFmpegConfig(extra_args=["-v", 42])

    def test_negative_timeout_raises(self):
        with pytest.raises(AssertionError):
            FFmpegConfig(timeout=-1)

    def test_zero_timeout_raises(self):
        with pytest.raises(AssertionError):
            FFmpegConfig(timeout=0)

    def test_empty_output_format_raises(self):
        with pytest.raises(AssertionError):
            FFmpegConfig(output_format="")

    def test_extra_args_is_copied(self):
        """Mutating the original list must not affect the config."""
        args = ["-v", "quiet"]
        cfg = FFmpegConfig(extra_args=args)
        args.append("--surprise")
        assert cfg.extra_args == ["-v", "quiet"]


# ---------------------------------------------------------------------------
# Config integration
# ---------------------------------------------------------------------------


class TestConfigFFmpegIntegration:
    def test_default_ffmpeg_config_created(self):
        cfg = Config()
        assert isinstance(cfg.ffmpeg_config, FFmpegConfig)
        assert cfg.ffmpeg_config.binary == "ffmpeg"

    def test_custom_ffmpeg_config(self):
        ff = FFmpegConfig(binary="avconv", timeout=30)
        cfg = Config(ffmpeg_config=ff)
        assert cfg.ffmpeg_config.binary == "avconv"
        assert cfg.ffmpeg_config.timeout == 30

    def test_wrong_type_raises(self):
        with pytest.raises(AssertionError):
            Config(ffmpeg_config={"binary": "ffmpeg"})


# ---------------------------------------------------------------------------
# loader.load() — SoundFile success (no ffmpeg)
# ---------------------------------------------------------------------------


class TestLoadSoundFileSuccess:
    def test_soundfile_succeeds_no_ffmpeg(self, tmp_path, monkeypatch):
        """When soundfile.read works, ffmpeg is never invoked."""
        import matchering.loader as loader_mod
        import soundfile as sf

        fake_data = _fake_wav()
        monkeypatch.setattr(sf, "read", lambda *a, **kw: fake_data)

        called = []
        monkeypatch.setattr(subprocess, "check_call", lambda *a, **kw: called.append(True))

        snd, sr = loader_mod.load("fake.mp3", "target", str(tmp_path))
        assert snd is not None
        assert sr == 44100
        assert called == [], "ffmpeg should NOT have been called"


# ---------------------------------------------------------------------------
# loader.load() — FFmpeg fallback
# ---------------------------------------------------------------------------


class TestLoadFFmpegFallback:
    """SoundFile raises 'unknown format' → ffmpeg fallback is triggered."""

    def _patch_soundfile_unknown_format(self, monkeypatch, sf_module):
        """Make sf.read raise 'unknown format' on the first call (the real
        file), then succeed on the second call (the temp WAV)."""
        call_count = {"n": 0}
        fake_data = _fake_wav()

        def fake_read(path, **kw):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("Error opening file: unknown format")
            return fake_data

        monkeypatch.setattr(sf_module, "read", fake_read)

    def test_ffmpeg_fallback_success(self, tmp_path, monkeypatch):
        import matchering.loader as loader_mod
        import soundfile as sf

        self._patch_soundfile_unknown_format(monkeypatch, sf)

        # Mock subprocess.check_call to succeed (and create no real file)
        # Also mock os.remove so it doesn't complain about missing temp file
        monkeypatch.setattr(subprocess, "check_call", lambda *a, **kw: None)
        monkeypatch.setattr(os, "remove", lambda *a, **kw: None)

        snd, sr = loader_mod.load("fake.mp3", "target", str(tmp_path))
        assert snd is not None
        assert sr == 44100

    def test_ffmpeg_not_found_raises_module_error(self, tmp_path, monkeypatch):
        """If ffmpeg binary is missing, load() raises ModuleError."""
        import matchering.loader as loader_mod
        import soundfile as sf

        self._patch_soundfile_unknown_format(monkeypatch, sf)

        def raise_fnf(*a, **kw):
            raise FileNotFoundError("ffmpeg not found")

        monkeypatch.setattr(subprocess, "check_call", raise_fnf)

        with pytest.raises(ModuleError, match="TARGET"):
            loader_mod.load("fake.mp3", "target", str(tmp_path))

    def test_ffmpeg_conversion_failure_raises_module_error(self, tmp_path, monkeypatch):
        """If ffmpeg fails to convert, load() raises ModuleError."""
        import matchering.loader as loader_mod
        import soundfile as sf

        self._patch_soundfile_unknown_format(monkeypatch, sf)

        def raise_cpe(*a, **kw):
            raise subprocess.CalledProcessError(1, "ffmpeg")

        monkeypatch.setattr(subprocess, "check_call", raise_cpe)

        with pytest.raises(ModuleError, match="REFERENCE"):
            loader_mod.load("fake.mp3", "reference", str(tmp_path))

    def test_ffmpeg_timeout_raises_module_error(self, tmp_path, monkeypatch):
        """If ffmpeg times out, load() raises ModuleError."""
        import matchering.loader as loader_mod
        import soundfile as sf

        self._patch_soundfile_unknown_format(monkeypatch, sf)

        def raise_timeout(*a, **kw):
            raise subprocess.TimeoutExpired("ffmpeg", kw.get("timeout", 60))

        ff_cfg = FFmpegConfig(timeout=60)
        monkeypatch.setattr(subprocess, "check_call", raise_timeout)

        with pytest.raises(ModuleError, match="TARGET"):
            loader_mod.load("fake.mp3", "target", str(tmp_path), ffmpeg_config=ff_cfg)


# ---------------------------------------------------------------------------
# FFmpeg command construction
# ---------------------------------------------------------------------------


class TestFFmpegCommandBuilding:
    def test_default_command(self):
        from matchering.loader import _build_ffmpeg_cmd as build

        cfg = FFmpegConfig()
        cmd = build(cfg, "/in.mp3", "/out.wav")
        assert cmd == ["ffmpeg", "-i", "/in.mp3", "/out.wav"]

    def test_custom_binary(self):
        from matchering.loader import _build_ffmpeg_cmd as build

        cfg = FFmpegConfig(binary="/opt/ffmpeg/bin/ffmpeg")
        cmd = build(cfg, "/in.mp3", "/out.wav")
        assert cmd[0] == "/opt/ffmpeg/bin/ffmpeg"

    def test_extra_args_inserted_before_output(self):
        from matchering.loader import _build_ffmpeg_cmd as build

        cfg = FFmpegConfig(extra_args=["-acodec", "pcm_s24le", "-ar", "48000"])
        cmd = build(cfg, "/in.mp3", "/out.wav")
        assert cmd == [
            "ffmpeg",
            "-i",
            "/in.mp3",
            "-acodec",
            "pcm_s24le",
            "-ar",
            "48000",
            "/out.wav",
        ]

    def test_timeout_passed_to_subprocess(self, tmp_path, monkeypatch):
        """Verify that the timeout value from FFmpegConfig reaches check_call."""
        import matchering.loader as loader_mod
        import soundfile as sf

        # Make soundfile fail to trigger ffmpeg path
        call_count = {"n": 0}
        fake_data = _fake_wav()

        def fake_read(path, **kw):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("unknown format")
            return fake_data

        monkeypatch.setattr(sf, "read", fake_read)
        monkeypatch.setattr(os, "remove", lambda *a, **kw: None)

        captured = {}

        def fake_check_call(cmd, **kw):
            captured["cmd"] = cmd
            captured["timeout"] = kw.get("timeout")

        monkeypatch.setattr(subprocess, "check_call", fake_check_call)

        ff_cfg = FFmpegConfig(timeout=120, extra_args=["-v", "quiet"])
        loader_mod.load("fake.mp3", "target", str(tmp_path), ffmpeg_config=ff_cfg)

        assert captured["timeout"] == 120
        assert "-v" in captured["cmd"]
        assert "quiet" in captured["cmd"]

    def test_output_format_used_for_temp_file(self, tmp_path, monkeypatch):
        """The temp file should use the configured output_format extension."""
        import matchering.loader as loader_mod
        import soundfile as sf

        call_count = {"n": 0}
        fake_data = _fake_wav()

        def fake_read(path, **kw):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("Format not recognised")
            return fake_data

        monkeypatch.setattr(sf, "read", fake_read)
        monkeypatch.setattr(os, "remove", lambda *a, **kw: None)

        captured = {}

        def fake_check_call(cmd, **kw):
            captured["cmd"] = cmd

        monkeypatch.setattr(subprocess, "check_call", fake_check_call)

        ff_cfg = FFmpegConfig(output_format="flac")
        loader_mod.load("fake.ogg", "reference", str(tmp_path), ffmpeg_config=ff_cfg)

        output_file = captured["cmd"][-1]
        assert output_file.endswith(".flac"), f"Expected .flac, got {output_file}"


# ---------------------------------------------------------------------------
# Backward compatibility
# ---------------------------------------------------------------------------


class TestBackwardCompatibility:
    def test_load_without_ffmpeg_config_arg(self, tmp_path, monkeypatch):
        """load() must still work when called without ffmpeg_config (core.py compat)."""
        import matchering.loader as loader_mod
        import soundfile as sf

        fake_data = _fake_wav()
        monkeypatch.setattr(sf, "read", lambda *a, **kw: fake_data)

        # 3-arg call (old signature)
        snd, sr = loader_mod.load("fake.wav", "target", str(tmp_path))
        assert snd is not None

    def test_config_without_ffmpeg_config(self):
        """Config() without ffmpeg_config should create a default one."""
        cfg = Config()
        assert cfg.ffmpeg_config.binary == "ffmpeg"
        assert cfg.ffmpeg_config.extra_args == []
