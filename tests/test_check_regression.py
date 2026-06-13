# -*- coding: utf-8 -*-

"""Regression tests: verify check() behavior is unchanged after refactoring."""

import numpy as np
import pytest
from matchering import Config
from matchering.checker import check, check_equality
from matchering.log.exceptions import ModuleError


class TestCheckRegression:
    def test_check_returns_stereo(self, stereo_sine_44100, config):
        arr, sr = stereo_sine_44100
        out_arr, out_sr = check(arr, sr, config, "target")
        assert out_sr == config.internal_sample_rate
        assert out_arr.shape[1] == 2

    def test_check_converts_mono(self, mono_sine_44100, config):
        arr, sr = mono_sine_44100
        out_arr, out_sr = check(arr, sr, config, "target")
        assert out_arr.shape[1] == 2  # mono -> stereo

    def test_check_raises_on_too_short(self, short_stereo, config):
        arr, sr = short_stereo
        with pytest.raises(ModuleError):
            check(arr, sr, config, "target")

    def test_check_raises_on_three_channels(self, three_channel, config):
        arr, sr = three_channel
        with pytest.raises(ModuleError):
            check(arr, sr, config, "target")

    def test_check_equality_raises(self):
        a = np.ones((100, 2))
        with pytest.raises(ModuleError):
            check_equality(a, a.copy())

    def test_check_equality_passes(self):
        a = np.ones((100, 2))
        b = np.zeros((100, 2))
        check_equality(a, b)  # should not raise
