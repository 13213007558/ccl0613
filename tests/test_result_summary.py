# -*- coding: utf-8 -*-

"""Tests for the optional audio summary emitted by ``mg.process``.

Two layers are covered:

* ``ResultSummary.from_result`` math and field pass-through for each of the
  three ``Result`` branches (limiter / no-limiter-normalized / no-limiter).
* ``mg.process(..., return_summary=...)`` routing: the default return value is
  unchanged (``None``), and when requested each ``Result`` branch is summarized
  from the correct in-memory array. The heavy DSP pipeline is mocked so the
  branch selection is exercised deterministically and no files are written.
"""

from unittest import mock

import numpy as np
import pytest

import matchering as mg


# A small stereo array with hand-computable statistics:
#   peak           = 0.5
#   max_peak_count = 4  (the four samples equal to +/-0.5)
#   rms            = sqrt(1.125 / 8) = 0.375
_KNOWN_ARRAY = np.array(
    [[0.5, -0.5], [0.25, -0.25], [0.5, 0.5], [0.0, 0.0]], dtype=np.float64
)


@pytest.mark.parametrize(
    "result, exp_subtype, exp_use_limiter, exp_normalize",
    [
        (mg.pcm16("master_16.wav"), "PCM_16", True, True),
        (
            mg.Result("master_24_no_limiter.wav", "PCM_24", use_limiter=False),
            "PCM_24",
            False,
            True,
        ),
        (
            mg.Result(
                "master_float_raw.wav",
                "FLOAT",
                use_limiter=False,
                normalize=False,
            ),
            "FLOAT",
            False,
            False,
        ),
    ],
)
def test_from_result_fields_per_branch(
    result, exp_subtype, exp_use_limiter, exp_normalize
):
    summary = mg.ResultSummary.from_result(result, _KNOWN_ARRAY)

    # Identifying metadata is copied straight from the Result branch.
    assert summary.file == result.file
    assert summary.subtype == exp_subtype
    assert summary.use_limiter is exp_use_limiter
    assert summary.normalize is exp_normalize

    # Statistics are computed from the in-memory array.
    assert summary.peak == pytest.approx(0.5)
    assert summary.max_peak_count == 4
    assert summary.rms == pytest.approx(0.375)

    # Plain Python scalar types, convenient for integrators to serialize.
    assert isinstance(summary.peak, float)
    assert isinstance(summary.rms, float)
    assert isinstance(summary.max_peak_count, int)


def test_from_result_constant_array_peak_count_covers_every_sample():
    result = mg.pcm16("constant.wav")
    array = np.full((100, 2), 0.7)

    summary = mg.ResultSummary.from_result(result, array)

    assert summary.peak == pytest.approx(0.7)
    assert summary.rms == pytest.approx(0.7)
    # Every sample sits at the peak, across both channels.
    assert summary.max_peak_count == 100 * 2


# --- Pipeline routing -------------------------------------------------------

# Distinct fill values per processed array so a summary can be traced back to
# the branch it came from purely by its peak.
_LIMITER_FILL = 0.9
_NO_LIMITER_NORMALIZED_FILL = 0.6
_NO_LIMITER_FILL = 0.3


def _branch_results():
    return [
        mg.pcm16("a.wav"),  # use_limiter=True            -> result
        mg.Result("b.wav", "PCM_24", use_limiter=False),  # normalize=True -> result_no_limiter_normalized
        mg.Result(
            "c.wav", "FLOAT", use_limiter=False, normalize=False
        ),  # -> result_no_limiter
    ]


def _run_mocked_process(results, return_summary):
    """Run ``mg.process`` with the DSP pipeline mocked out.

    Returns ``(output, save_mock, samples)`` where ``samples`` is the length of
    the synthetic arrays so callers can assert peak counts.
    """
    config = mg.Config(allow_equality=True, temp_folder=".")
    samples = config.fft_size + 10
    audio = np.zeros((samples, 2), dtype=np.float64)

    processed = (
        np.full((samples, 2), _LIMITER_FILL),
        np.full((samples, 2), _NO_LIMITER_FILL),
        np.full((samples, 2), _NO_LIMITER_NORMALIZED_FILL),
    )
    save_mock = mock.Mock()

    with mock.patch(
        "matchering.core.load",
        return_value=(audio, config.internal_sample_rate),
    ), mock.patch(
        "matchering.core.check",
        side_effect=lambda array, sr, cfg, name: (array, sr),
    ), mock.patch(
        "matchering.core.main", return_value=processed
    ), mock.patch(
        "matchering.core.save", save_mock
    ):
        output = mg.process(
            target="target.wav",
            reference="reference.wav",
            results=results,
            config=config,
            return_summary=return_summary,
        )
    return output, save_mock, samples


def test_process_returns_none_by_default():
    output, save_mock, _ = _run_mocked_process(_branch_results(), return_summary=False)

    assert output is None
    # Every requested result was still exported.
    assert save_mock.call_count == 3


def test_process_return_summary_omitted_keeps_none_default():
    # Same as above but exercising the actual default argument value.
    results = _branch_results()
    config = mg.Config(allow_equality=True, temp_folder=".")
    samples = config.fft_size + 10
    audio = np.zeros((samples, 2), dtype=np.float64)
    processed = (
        np.full((samples, 2), _LIMITER_FILL),
        np.full((samples, 2), _NO_LIMITER_FILL),
        np.full((samples, 2), _NO_LIMITER_NORMALIZED_FILL),
    )

    with mock.patch(
        "matchering.core.load",
        return_value=(audio, config.internal_sample_rate),
    ), mock.patch(
        "matchering.core.check",
        side_effect=lambda array, sr, cfg, name: (array, sr),
    ), mock.patch(
        "matchering.core.main", return_value=processed
    ), mock.patch(
        "matchering.core.save"
    ):
        output = mg.process(
            target="target.wav",
            reference="reference.wav",
            results=results,
            config=config,
        )

    assert output is None


def test_process_summaries_map_each_branch_to_its_array():
    results = _branch_results()
    output, save_mock, samples = _run_mocked_process(results, return_summary=True)

    assert isinstance(output, list)
    assert len(output) == 3
    assert all(isinstance(item, mg.ResultSummary) for item in output)
    assert save_mock.call_count == 3

    limiter, no_limiter_normalized, no_limiter = output

    # Limiter branch -> result (filled with _LIMITER_FILL)
    assert limiter.subtype == "PCM_16"
    assert limiter.use_limiter is True
    assert limiter.normalize is True
    assert limiter.peak == pytest.approx(_LIMITER_FILL)
    assert limiter.rms == pytest.approx(_LIMITER_FILL)
    assert limiter.max_peak_count == samples * 2

    # No-limiter + normalize -> result_no_limiter_normalized
    assert no_limiter_normalized.subtype == "PCM_24"
    assert no_limiter_normalized.use_limiter is False
    assert no_limiter_normalized.normalize is True
    assert no_limiter_normalized.peak == pytest.approx(_NO_LIMITER_NORMALIZED_FILL)

    # No-limiter + non-normalized -> result_no_limiter
    assert no_limiter.subtype == "FLOAT"
    assert no_limiter.use_limiter is False
    assert no_limiter.normalize is False
    assert no_limiter.peak == pytest.approx(_NO_LIMITER_FILL)


def test_process_summary_files_match_requested_results():
    results = _branch_results()
    output, _, _ = _run_mocked_process(results, return_summary=True)

    assert [item.file for item in output] == [r.file for r in results]
