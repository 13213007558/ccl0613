#!/usr/bin/env python3
# Copyright (c) Megvii Inc. All rights reserved.

"""Tests for BaseExp.merge() and BaseExp.explain_opts()."""

import pytest

from yolox.exp import Exp


@pytest.fixture
def exp():
    return Exp()


# ── merge() regression tests ──────────────────────────────────────────────


class TestMerge:
    def test_scalar_int(self, exp):
        exp.merge(["max_epoch", "50"])
        assert exp.max_epoch == 50
        assert isinstance(exp.max_epoch, int)

    def test_scalar_float(self, exp):
        exp.merge(["basic_lr_per_img", "0.002"])
        assert exp.basic_lr_per_img == pytest.approx(0.002)

    def test_bool_true(self, exp):
        exp.ema = False
        exp.merge(["ema", "True"])
        assert exp.ema is True

    def test_bool_false(self, exp):
        exp.merge(["ema", "False"])
        assert exp.ema is False

    def test_bool_false_lowercase(self, exp):
        exp.merge(["ema", "false"])
        assert exp.ema is False

    def test_list_from_tuple(self, exp):
        exp.merge(["input_size", "416,416"])
        assert exp.input_size == [416, 416]

    def test_unknown_key_silently_dropped(self, exp):
        old = vars(exp).copy()
        exp.merge(["totally_fake_key", "999"])
        assert vars(exp) == old

    def test_odd_length_raises(self, exp):
        with pytest.raises(AssertionError):
            exp.merge(["max_epoch"])


# ── explain_opts() tests ─────────────────────────────────────────────────


class TestExplainOpts:
    def test_applied_fields(self, exp):
        report = exp.explain_opts(["max_epoch", "50"], verbose=False)
        assert len(report["applied"]) == 1
        entry = report["applied"][0]
        assert entry["field"] == "max_epoch"
        assert entry["old"] == 300
        assert entry["new"] == 50
        assert entry["old_type"] == "int"
        assert entry["new_type"] == "int"

    def test_ignored_keys(self, exp):
        report = exp.explain_opts(
            ["max_epoch", "50", "bogus_key", "1"], verbose=False
        )
        assert report["ignored"] == ["bogus_key"]
        assert len(report["applied"]) == 1

    def test_does_not_mutate_exp(self, exp):
        original = exp.max_epoch
        exp.explain_opts(["max_epoch", "1"], verbose=False)
        assert exp.max_epoch == original

    def test_bool_warning(self, exp):
        report = exp.explain_opts(["ema", "maybe"], verbose=False)
        assert any("ambiguous" in w for w in report["warnings"])

    def test_none_source_warning(self, exp):
        report = exp.explain_opts(["seed", "42"], verbose=False)
        assert any("None by default" in w for w in report["warnings"])

    def test_bool_conversion_correct(self, exp):
        report = exp.explain_opts(["ema", "False"], verbose=False)
        assert report["applied"][0]["new"] is False

    def test_list_conversion(self, exp):
        report = exp.explain_opts(["input_size", "320,320"], verbose=False)
        entry = report["applied"][0]
        assert entry["new"] == [320, 320]
        assert "tuple" in entry["note"] or "list" in entry["note"]

    def test_odd_length_raises(self, exp):
        with pytest.raises(AssertionError):
            exp.explain_opts(["max_epoch"])

    def test_empty_opts(self, exp):
        report = exp.explain_opts([], verbose=False)
        assert report["applied"] == []
        assert report["ignored"] == []
        assert report["warnings"] == []
