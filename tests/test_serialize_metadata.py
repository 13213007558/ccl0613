# -*- coding: utf-8 -*-
import json
import logging

import numpy as np
import pytest

from ffsubsync.constants import (
    DEFAULT_VAD,
    SAMPLE_RATE,
    SERIALIZED_SPEECH_METADATA_KEY,
)
from ffsubsync.ffsubsync import (
    _build_speech_metadata,
    make_parser,
    make_reference_pipe,
)
from ffsubsync.speech_transformers import DeserializeSpeechTransformer


def _args(*argv):
    return make_parser().parse_args(list(argv))


def _write_npz(path, speech, metadata=None):
    payload = {"speech": np.asarray(speech, dtype=float)}
    if metadata is not None:
        payload[SERIALIZED_SPEECH_METADATA_KEY] = json.dumps(metadata)
    np.savez_compressed(str(path), **payload)
    return str(path)


# --------------------------------------------------------------------------- #
# write side: metadata is derived from the args used to generate the cache
# --------------------------------------------------------------------------- #


def test_build_metadata_for_video_resolves_vad_and_start():
    meta = _build_speech_metadata(
        _args("movie.mkv", "--vad", "webrtc", "--start-seconds", "30")
    )
    assert meta == {"sample_rate": SAMPLE_RATE, "start_seconds": 30, "vad": "webrtc"}


def test_build_metadata_for_video_records_default_vad():
    # no --vad given, but a video reference still runs the default detector
    meta = _build_speech_metadata(_args("movie.mkv"))
    assert meta["vad"] == DEFAULT_VAD
    assert meta["sample_rate"] == SAMPLE_RATE
    assert meta["start_seconds"] == 0


def test_build_metadata_for_subtitle_reference_has_no_vad():
    # VAD does not apply when extracting speech from subtitles
    assert _build_speech_metadata(_args("ref.srt"))["vad"] is None


def test_serialize_payload_contains_metadata(tmp_path):
    # the JSON we persist must round-trip back to the same dict
    meta = _build_speech_metadata(_args("movie.mkv", "--start-seconds", "12"))
    path = _write_npz(tmp_path / "ref.npz", [1.0, 0.0], meta)
    with np.load(path) as data:
        assert SERIALIZED_SPEECH_METADATA_KEY in data.files
        assert json.loads(data[SERIALIZED_SPEECH_METADATA_KEY].item()) == meta


# --------------------------------------------------------------------------- #
# load side: matching metadata is silent, speech values are decoded correctly
# --------------------------------------------------------------------------- #


def test_roundtrip_matching_metadata_is_silent(tmp_path, caplog):
    path = _write_npz(
        tmp_path / "ref.npz",
        [1.0, 1.0, 0.4, 1.0],
        {"sample_rate": SAMPLE_RATE, "start_seconds": 5, "vad": "webrtc"},
    )
    transformer = DeserializeSpeechTransformer(
        0.0, sample_rate=SAMPLE_RATE, start_seconds=5, vad="webrtc"
    )
    with caplog.at_level(logging.WARNING):
        transformer.fit(path)
    assert caplog.records == []
    # sub-1.0 entries collapse to the non-speech label
    np.testing.assert_array_equal(
        transformer.transform(), np.array([1.0, 1.0, 0.0, 1.0])
    )


@pytest.mark.parametrize(
    "field,cached,current,needle",
    [
        ("sample_rate", 50, {"sample_rate": SAMPLE_RATE}, "sample rate"),
        ("start_seconds", 30, {"start_seconds": 0}, "start_seconds"),
        ("vad", "auditok", {"vad": "webrtc"}, "VAD"),
    ],
)
def test_mismatched_metadata_warns(tmp_path, caplog, field, cached, current, needle):
    meta = {"sample_rate": SAMPLE_RATE, "start_seconds": 0, "vad": "webrtc"}
    meta[field] = cached
    path = _write_npz(tmp_path / "ref.npz", [1.0, 0.0], meta)
    kwargs = {"sample_rate": SAMPLE_RATE, "start_seconds": 0, "vad": "webrtc"}
    kwargs.update(current)
    with caplog.at_level(logging.WARNING):
        DeserializeSpeechTransformer(0.0, **kwargs).fit(path)
    warnings = [r.getMessage() for r in caplog.records]
    assert len(warnings) == 1
    assert needle in warnings[0]
    assert repr(cached) in warnings[0]


def test_unspecified_current_param_does_not_warn(tmp_path, caplog):
    # vad is None on the deserialize path unless --vad is passed; an unspecified
    # value must not be treated as a mismatch even if the cache recorded one
    path = _write_npz(
        tmp_path / "ref.npz",
        [1.0, 0.0],
        {"sample_rate": SAMPLE_RATE, "start_seconds": 0, "vad": "auditok"},
    )
    transformer = DeserializeSpeechTransformer(
        0.0, sample_rate=SAMPLE_RATE, start_seconds=0, vad=None
    )
    with caplog.at_level(logging.WARNING):
        transformer.fit(path)
    assert caplog.records == []


# --------------------------------------------------------------------------- #
# backwards compatibility: legacy caches load without error or warning
# --------------------------------------------------------------------------- #


def test_legacy_npy_without_metadata(tmp_path, caplog):
    path = str(tmp_path / "ref.npy")
    np.save(path, np.array([1.0, 0.0, 1.0]))
    transformer = DeserializeSpeechTransformer(
        0.0, sample_rate=SAMPLE_RATE, start_seconds=999, vad="webrtc"
    )
    with caplog.at_level(logging.WARNING):
        transformer.fit(path)
    assert caplog.records == []
    np.testing.assert_array_equal(transformer.transform(), np.array([1.0, 0.0, 1.0]))


def test_speech_only_npz_without_metadata(tmp_path, caplog):
    # an .npz produced before this change has no metadata key
    path = _write_npz(tmp_path / "ref.npz", [1.0, 0.4])
    transformer = DeserializeSpeechTransformer(
        0.0, sample_rate=SAMPLE_RATE, start_seconds=42, vad="webrtc"
    )
    with caplog.at_level(logging.WARNING):
        transformer.fit(path)
    assert caplog.records == []
    np.testing.assert_array_equal(transformer.transform(), np.array([1.0, 0.0]))


def test_npz_missing_speech_array_raises(tmp_path):
    path = str(tmp_path / "ref.npz")
    np.savez_compressed(path, not_speech=np.array([1.0]))
    with pytest.raises(ValueError):
        DeserializeSpeechTransformer(0.0).fit(path)


# --------------------------------------------------------------------------- #
# wiring: the deserialize pipeline receives the parameters in effect
# --------------------------------------------------------------------------- #


def test_make_reference_pipe_threads_metadata_expectations():
    args = _args("cached_ref.npz", "--start-seconds", "7")
    transformer = make_reference_pipe(args).named_steps["deserialize"]
    assert isinstance(transformer, DeserializeSpeechTransformer)
    assert transformer._sample_rate == SAMPLE_RATE
    assert transformer._start_seconds == 7
