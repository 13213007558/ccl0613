# -*- coding: utf-8 -*-
import logging
import os
import tempfile

import numpy as np
import pytest

from ffsubsync.speech_transformers import (
    DeserializeSpeechTransformer,
    SERIALIZED_METADATA_KEYS,
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _make_speech(length: int = 200) -> np.ndarray:
    """Create a fake speech array: 1.0 for speech, 0.0 for silence."""
    arr = np.zeros(length, dtype=float)
    arr[10:50] = 1.0
    arr[80:120] = 1.0
    return arr


def _save_with_metadata(path: str, speech: np.ndarray, **meta):
    """Replicate the serialization logic from _run_impl."""
    kwargs = {"speech": speech}
    for k, v in meta.items():
        if isinstance(v, str):
            kwargs[k] = np.array(v)
        elif isinstance(v, float):
            kwargs[k] = np.float64(v)
        else:
            kwargs[k] = np.int32(v)
    np.savez_compressed(path, **kwargs)
    # savez_compressed always appends .npz; handle that.
    actual = path if path.endswith(".npz") else path + ".npz"
    return actual


_DEFAULT_META = {
    "metadata_version": 1,
    "sample_rate": 100,
    "start_seconds": 0,
    "frame_rate": 48000,
    "non_speech_label": 0.0,
    "vad": "subs_then_webrtc",
}


# ---------------------------------------------------------------------------
# round-trip with metadata
# ---------------------------------------------------------------------------


class TestRoundTrip:
    def test_load_with_matching_metadata_no_warnings(self, caplog):
        speech = _make_speech()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ref.npz")
            _save_with_metadata(path, speech, **_DEFAULT_META)

            with caplog.at_level(logging.WARNING, logger="ffsubsync"):
                dt = DeserializeSpeechTransformer(
                    non_speech_label=0.0,
                    expected_sample_rate=100,
                    expected_start_seconds=0,
                    expected_vad="subs_then_webrtc",
                    expected_frame_rate=48000,
                    expected_non_speech_label=0.0,
                ).fit(path)

            result = dt.transform()
            # speech frames preserved, silence → non_speech_label
            assert result[20] == 1.0
            assert result[0] == 0.0
            assert not any(
                "was serialized with" in r.message for r in caplog.records
            )

    def test_metadata_keys_are_complete(self):
        """The documented key set matches what we actually write."""
        expected = {
            "metadata_version",
            "sample_rate",
            "start_seconds",
            "frame_rate",
            "non_speech_label",
            "vad",
        }
        assert set(SERIALIZED_METADATA_KEYS) == expected


# ---------------------------------------------------------------------------
# mismatch warnings
# ---------------------------------------------------------------------------


class TestMismatchWarnings:
    def _save_and_load(self, tmpdir, save_meta, load_expected, caplog):
        speech = _make_speech()
        path = os.path.join(tmpdir, "ref.npz")
        actual = _save_with_metadata(path, speech, **save_meta)

        with caplog.at_level(logging.WARNING, logger="ffsubsync"):
            dt = DeserializeSpeechTransformer(
                non_speech_label=load_expected.get("non_speech_label", 0.0),
                expected_sample_rate=load_expected.get("sample_rate"),
                expected_start_seconds=load_expected.get("start_seconds"),
                expected_vad=load_expected.get("vad"),
                expected_frame_rate=load_expected.get("frame_rate"),
                expected_non_speech_label=load_expected.get("non_speech_label"),
            ).fit(actual)
        return dt, caplog

    def test_sample_rate_mismatch_warns(self, caplog):
        with tempfile.TemporaryDirectory() as d:
            _, caplog = self._save_and_load(
                d,
                save_meta=_DEFAULT_META,
                load_expected={**_DEFAULT_META, "sample_rate": 200},
                caplog=caplog,
            )
            messages = [r.message for r in caplog.records]
            assert any("sample_rate" in m for m in messages)

    def test_vad_mismatch_warns(self, caplog):
        with tempfile.TemporaryDirectory() as d:
            _, caplog = self._save_and_load(
                d,
                save_meta=_DEFAULT_META,
                load_expected={**_DEFAULT_META, "vad": "silero"},
                caplog=caplog,
            )
            messages = [r.message for r in caplog.records]
            assert any("vad" in m for m in messages)

    def test_start_seconds_mismatch_warns(self, caplog):
        with tempfile.TemporaryDirectory() as d:
            _, caplog = self._save_and_load(
                d,
                save_meta=_DEFAULT_META,
                load_expected={**_DEFAULT_META, "start_seconds": 30},
                caplog=caplog,
            )
            messages = [r.message for r in caplog.records]
            assert any("start_seconds" in m for m in messages)

    def test_frame_rate_mismatch_warns(self, caplog):
        with tempfile.TemporaryDirectory() as d:
            _, caplog = self._save_and_load(
                d,
                save_meta=_DEFAULT_META,
                load_expected={**_DEFAULT_META, "frame_rate": 44100},
                caplog=caplog,
            )
            messages = [r.message for r in caplog.records]
            assert any("frame_rate" in m for m in messages)

    def test_no_warning_when_expected_is_none(self, caplog):
        """Passing None for all expected values suppresses all warnings."""
        with tempfile.TemporaryDirectory() as d:
            speech = _make_speech()
            path = os.path.join(d, "ref.npz")
            actual = _save_with_metadata(path, speech, **_DEFAULT_META)

            with caplog.at_level(logging.WARNING, logger="ffsubsync"):
                DeserializeSpeechTransformer(
                    non_speech_label=0.0,
                ).fit(actual)

            assert not any(
                "was serialized with" in r.message for r in caplog.records
            )


# ---------------------------------------------------------------------------
# backward compatibility: bare .npy
# ---------------------------------------------------------------------------


class TestBackwardCompatNpy:
    def test_load_bare_npy(self):
        speech = _make_speech()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ref.npy")
            np.save(path, speech)

            dt = DeserializeSpeechTransformer(non_speech_label=0.0).fit(path)
            result = dt.transform()
            assert result[20] == 1.0
            assert result[0] == 0.0

    def test_load_bare_npy_with_expected_no_crash(self, caplog):
        """Expected params are silently ignored when metadata is absent."""
        speech = _make_speech()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ref.npy")
            np.save(path, speech)

            with caplog.at_level(logging.WARNING, logger="ffsubsync"):
                dt = DeserializeSpeechTransformer(
                    non_speech_label=0.0,
                    expected_sample_rate=100,
                    expected_vad="webrtc",
                ).fit(path)

            result = dt.transform()
            assert result[20] == 1.0
            # No metadata → no mismatch warnings
            assert not any(
                "was serialized with" in r.message for r in caplog.records
            )


# ---------------------------------------------------------------------------
# backward compatibility: old .npz with only "speech" key
# ---------------------------------------------------------------------------


class TestBackwardCompatOldNpz:
    def test_load_old_npz_speech_only(self):
        speech = _make_speech()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ref.npz")
            np.savez_compressed(path, speech=speech)

            dt = DeserializeSpeechTransformer(non_speech_label=0.0).fit(path)
            result = dt.transform()
            assert result[20] == 1.0
            assert result[0] == 0.0

    def test_load_old_npz_no_warning_even_with_expected(self, caplog):
        """Old .npz without metadata should not warn, even if expected values are set."""
        speech = _make_speech()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ref.npz")
            np.savez_compressed(path, speech=speech)

            with caplog.at_level(logging.WARNING, logger="ffsubsync"):
                DeserializeSpeechTransformer(
                    non_speech_label=0.0,
                    expected_sample_rate=100,
                    expected_vad="webrtc",
                    expected_frame_rate=48000,
                ).fit(path)

            assert not any(
                "was serialized with" in r.message for r in caplog.records
            )


# ---------------------------------------------------------------------------
# error cases
# ---------------------------------------------------------------------------


class TestErrorCases:
    def test_missing_speech_key_raises(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ref.npz")
            np.savez_compressed(path, not_speech=np.array([1, 2, 3]))

            dt = DeserializeSpeechTransformer(non_speech_label=0.0)
            with pytest.raises(ValueError, match='could not find "speech"'):
                dt.fit(path)

    def test_non_speech_label_applied(self):
        """Values < 1.0 should be replaced with non_speech_label."""
        speech = np.array([0.0, 0.5, 0.99, 1.0, 2.0])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ref.npy")
            np.save(path, speech)

            dt = DeserializeSpeechTransformer(non_speech_label=-1.0).fit(path)
            result = dt.transform()
            assert result[0] == -1.0
            assert result[1] == -1.0
            assert result[2] == -1.0
            assert result[3] == 1.0
            assert result[4] == 2.0
