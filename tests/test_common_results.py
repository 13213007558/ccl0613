# -*- coding: utf-8 -*-

"""Lightweight tests for the ``common_results`` helper.

These tests only inspect the ``Result`` objects that ``common_results`` builds;
they do not run ``mg.process`` or touch any audio files. They can be run with
``pytest`` or directly with ``python tests/test_common_results.py``.
"""

import os
import sys

# Allow running this file directly (python tests/test_common_results.py) without
# installing the package, by making the repository root importable.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import matchering as mg
from matchering import Result


def test_returns_three_result_objects():
    results = mg.common_results()
    assert isinstance(results, list)
    assert len(results) == 3
    assert all(isinstance(r, Result) for r in results)


def test_default_subtypes_and_flags():
    main, no_limiter, float_raw = mg.common_results()

    # 16-bit main master: limiter on, normalized
    assert main.subtype == "PCM_16"
    assert main.use_limiter is True
    assert main.normalize is True

    # 24-bit: normalized, no limiter
    assert no_limiter.subtype == "PCM_24"
    assert no_limiter.use_limiter is False
    assert no_limiter.normalize is True

    # 32-bit float: non-normalized, no limiter
    assert float_raw.subtype == "FLOAT"
    assert float_raw.use_limiter is False
    assert float_raw.normalize is False


def test_custom_file_paths_are_used():
    results = mg.common_results("a.wav", "b.wav", "c.wav")
    assert [r.file for r in results] == ["a.wav", "b.wav", "c.wav"]


def test_main_output_matches_pcm16():
    main = mg.common_results()[0]
    reference = mg.pcm16(main.file)
    assert main.subtype == reference.subtype
    assert main.use_limiter == reference.use_limiter
    assert main.normalize == reference.normalize


if __name__ == "__main__":
    test_returns_three_result_objects()
    test_default_subtypes_and_flags()
    test_custom_file_paths_are_used()
    test_main_output_matches_pcm16()
    print("All common_results tests passed.")
