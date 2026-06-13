# -*- coding: utf-8 -*-

"""Lightweight tests for the optional progress callback added to the
Matchering processing pipeline.

These tests avoid any real audio/DSP work: the heavy collaborators are
monkeypatched so we can assert the *stable* stage order and percentages that a
UI would receive, on both the normal-results and preview paths.
"""

import matchering as mg
from matchering import progress as P
import matchering.core as core
import matchering.stages as stages_mod


EXPECTED_TABLE = {
    "loading": 0,
    "matching_levels": 15,
    "matching_frequencies": 30,
    "correcting_levels": 50,
    "finalizing": 70,
    "exporting": 85,
    "making_preview": 93,
    "completed": 100,
}


# --------------------------------------------------------------------------- #
# progress module: the table and the reporter factory
# --------------------------------------------------------------------------- #


def test_stage_percentages_match_expected_contract():
    # The exact mapping is part of the public contract; pin it down.
    assert P.STAGE_PERCENTAGES == EXPECTED_TABLE


def test_stage_percentages_are_bounded_and_strictly_increasing():
    values = list(P.STAGE_PERCENTAGES.values())
    assert values[0] == 0
    assert values[-1] == 100
    assert all(isinstance(v, int) and 0 <= v <= 100 for v in values)
    # Emission order is the insertion order; it must move forward only.
    assert all(earlier < later for earlier, later in zip(values, values[1:]))


def test_make_reporter_none_is_a_noop():
    report = P.make_reporter(None)
    # Must not raise and must not return anything meaningful.
    assert report(P.MATCHING_LEVELS) is None
    assert report(P.COMPLETED) is None


def test_make_reporter_forwards_percentage_and_stage():
    events = []
    report = P.make_reporter(lambda percentage, stage: events.append((percentage, stage)))
    report(P.MATCHING_LEVELS)
    report(P.COMPLETED)
    assert events == [(15, "matching_levels"), (100, "completed")]


# --------------------------------------------------------------------------- #
# process(): end-to-end stage ordering on both paths (collaborators stubbed)
# --------------------------------------------------------------------------- #


def _fake_main(
    target,
    reference,
    config,
    need_default=False,
    need_no_limiter=False,
    need_no_limiter_normalized=False,
    report=P._noop_report,
):
    # Mimic the real main(): emit the four DSP sub-stages in order.
    report(P.MATCHING_LEVELS)
    report(P.MATCHING_FREQUENCIES)
    report(P.CORRECTING_LEVELS)
    report(P.FINALIZING)
    return "RESULT", None, None


def _patch_pipeline(monkeypatch, preview_calls):
    monkeypatch.setattr(core, "get_temp_folder", lambda results: "/tmp")
    monkeypatch.setattr(core, "load", lambda path, name, temp: (object(), 44100))
    monkeypatch.setattr(core, "check", lambda audio, sr, config, name: (audio, 44100))
    monkeypatch.setattr(core, "check_equality", lambda a, b: None)
    monkeypatch.setattr(core, "channel_count", lambda audio: 2)
    monkeypatch.setattr(core, "size", lambda audio: 10000)
    monkeypatch.setattr(core, "save", lambda *a, **k: None)
    monkeypatch.setattr(core, "main", _fake_main)
    monkeypatch.setattr(
        core, "create_preview", lambda *a, **k: preview_calls.append(True)
    )


def test_process_normal_path_emits_stable_sequence(monkeypatch):
    preview_calls = []
    _patch_pipeline(monkeypatch, preview_calls)

    events = []
    mg.process(
        "target.wav",
        "reference.wav",
        [mg.pcm16("out.wav")],
        progress=lambda percentage, stage: events.append((percentage, stage)),
    )

    assert events == [
        (0, "loading"),
        (15, "matching_levels"),
        (30, "matching_frequencies"),
        (50, "correcting_levels"),
        (70, "finalizing"),
        (85, "exporting"),
        (100, "completed"),
    ]
    # The preview path must not run when no preview is requested.
    assert preview_calls == []


def test_process_preview_path_inserts_making_preview(monkeypatch):
    preview_calls = []
    _patch_pipeline(monkeypatch, preview_calls)

    events = []
    mg.process(
        "target.wav",
        "reference.wav",
        [mg.pcm16("out.wav")],
        preview_target=mg.pcm16("preview.wav"),
        progress=lambda percentage, stage: events.append((percentage, stage)),
    )

    assert events == [
        (0, "loading"),
        (15, "matching_levels"),
        (30, "matching_frequencies"),
        (50, "correcting_levels"),
        (70, "finalizing"),
        (85, "exporting"),
        (93, "making_preview"),
        (100, "completed"),
    ]
    assert preview_calls == [True]


def test_process_without_callback_runs_unchanged(monkeypatch):
    preview_calls = []
    _patch_pipeline(monkeypatch, preview_calls)

    # Default progress=None: must complete without error (behavior unchanged).
    assert mg.process("target.wav", "reference.wav", [mg.pcm16("out.wav")]) is None


# --------------------------------------------------------------------------- #
# main(): the real function emits the four DSP stages in order
# --------------------------------------------------------------------------- #


def test_main_emits_dsp_stages_in_order(monkeypatch):
    monkeypatch.setattr(stages_mod, "__match_levels", lambda *a, **k: (0,) * 10)
    monkeypatch.setattr(stages_mod, "__match_frequencies", lambda *a, **k: (None, None))
    monkeypatch.setattr(stages_mod, "__correct_levels", lambda *a, **k: None)
    monkeypatch.setattr(stages_mod, "__finalize", lambda *a, **k: (None, None, None))

    stages = []
    report = P.make_reporter(lambda percentage, stage: stages.append(stage))
    stages_mod.main(None, None, mg.Config(), report=report)

    assert stages == [
        "matching_levels",
        "matching_frequencies",
        "correcting_levels",
        "finalizing",
    ]
