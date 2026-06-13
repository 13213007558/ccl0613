# -*- coding: utf-8 -*-

import os
import pytest
import matchering as mg


class TestPcm16:
    def test_returns_result(self):
        r = mg.pcm16("out.wav")
        assert isinstance(r, mg.Result)

    def test_subtype(self):
        r = mg.pcm16("out.wav")
        assert r.subtype == "PCM_16"

    def test_defaults(self):
        r = mg.pcm16("out.wav")
        assert r.use_limiter is True
        assert r.normalize is True

    def test_file_path(self):
        r = mg.pcm16("some/path/out.wav")
        assert r.file == "some/path/out.wav"


class TestPcm24:
    def test_returns_result(self):
        r = mg.pcm24("out.wav")
        assert isinstance(r, mg.Result)

    def test_subtype(self):
        r = mg.pcm24("out.wav")
        assert r.subtype == "PCM_24"

    def test_defaults(self):
        r = mg.pcm24("out.wav")
        assert r.use_limiter is True
        assert r.normalize is True


class TestDeliveryResults:
    def test_returns_list(self):
        results = mg.delivery_results("my_song.wav")
        assert isinstance(results, list)

    def test_returns_three_results(self):
        results = mg.delivery_results("my_song.wav")
        assert len(results) == 3

    def test_all_are_result_instances(self):
        results = mg.delivery_results("my_song.wav")
        for r in results:
            assert isinstance(r, mg.Result)

    def test_first_result_16bit_master(self):
        results = mg.delivery_results("my_song.wav")
        r = results[0]
        assert r.subtype == "PCM_16"
        assert r.use_limiter is True
        assert r.normalize is True
        assert r.file.endswith("_16bit_master.wav")

    def test_second_result_24bit_nolimiter(self):
        results = mg.delivery_results("my_song.wav")
        r = results[1]
        assert r.subtype == "PCM_24"
        assert r.use_limiter is False
        assert r.normalize is True
        assert r.file.endswith("_24bit_nolimiter.wav")

    def test_third_result_32bit_float_raw(self):
        results = mg.delivery_results("my_song.wav")
        r = results[2]
        assert r.subtype == "FLOAT"
        assert r.use_limiter is False
        assert r.normalize is False
        assert r.file.endswith("_32bit_float_raw.wav")

    def test_stem_preserved(self):
        results = mg.delivery_results("some/path/my_track.wav")
        stems = [os.path.basename(r.file) for r in results]
        assert stems[0].startswith("my_track_")
        assert stems[1].startswith("my_track_")
        assert stems[2].startswith("my_track_")

    def test_extension_replaced(self):
        results = mg.delivery_results("song.flac")
        for r in results:
            assert r.file.endswith(".wav")

    def test_works_with_flac_input(self):
        # Even if input is .flac, output is .wav (delivery standard)
        results = mg.delivery_results("input.flac")
        assert all(r.file.endswith(".wav") for r in results)

    def test_path_preserved(self):
        results = mg.delivery_results("output/masters/song.wav")
        assert results[0].file.startswith("output/masters/")

    def test_empty_stem(self):
        results = mg.delivery_results(".wav")
        assert len(results) == 3


class TestResultValidation:
    def test_invalid_format_raises(self):
        with pytest.raises(TypeError):
            mg.Result("out.xyz", "PCM_16")

    def test_invalid_subtype_raises(self):
        with pytest.raises(TypeError):
            mg.Result("out.wav", "INVALID_SUBTYPE")

    def test_valid_result(self):
        r = mg.Result("out.wav", "PCM_16")
        assert r.file == "out.wav"
        assert r.subtype == "PCM_16"
        assert r.use_limiter is True
        assert r.normalize is True

    def test_custom_flags(self):
        r = mg.Result("out.wav", "FLOAT", use_limiter=False, normalize=False)
        assert r.use_limiter is False
        assert r.normalize is False
