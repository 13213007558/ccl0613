#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.
"""
Offline tests for YOLOX MLflow environment-variable checklist / validation.

These tests intentionally do NOT require ``mlflow`` to be installed or a
tracking server to be running.  All validation logic lives in
``yolox.utils.mlflow_env`` which has zero heavy dependencies.
"""

import json
import unittest

from yolox.utils.mlflow_env import (
    MLFLOW_ENV_SPEC,
    EnvVarSpec,
    generate_env_checklist,
    generate_env_template,
    print_env_report,
    validate_env_config,
    _SPEC_BY_NAME,
    _validate_one,
    _mask_value,
    _SENSITIVE_MASK,
)


# ======================================================================
# Helper
# ======================================================================

def _env(**overrides):
    """Build a minimal env dict with only the given keys set."""
    return dict(overrides)


# ======================================================================
# EnvVarSpec catalogue sanity
# ======================================================================

class TestEnvSpec(unittest.TestCase):
    """Tests for the static MLFLOW_ENV_SPEC catalogue."""

    def test_spec_not_empty(self):
        self.assertGreater(len(MLFLOW_ENV_SPEC), 0)

    def test_all_names_unique(self):
        names = [s.name for s in MLFLOW_ENV_SPEC]
        self.assertEqual(len(names), len(set(names)))

    def test_spec_lookup(self):
        self.assertIn("MLFLOW_TRACKING_URI", _SPEC_BY_NAME)
        self.assertIn("DATABRICKS_TOKEN", _SPEC_BY_NAME)

    def test_sensitive_vars_flagged(self):
        sensitive = [s for s in MLFLOW_ENV_SPEC if s.sensitive]
        sensitive_names = {s.name for s in sensitive}
        self.assertIn("DATABRICKS_TOKEN", sensitive_names)
        # Tracking URI is NOT sensitive
        self.assertNotIn("MLFLOW_TRACKING_URI", sensitive_names)

    def test_var_types_valid(self):
        allowed = {"str", "bool", "int", "json"}
        for spec in MLFLOW_ENV_SPEC:
            self.assertIn(spec.var_type, allowed,
                          "Bad var_type for {}".format(spec.name))


# ======================================================================
# Value masking
# ======================================================================

class TestMasking(unittest.TestCase):

    def test_none_renders_as_unset(self):
        self.assertEqual(_mask_value(None, sensitive=False), "(unset)")
        self.assertEqual(_mask_value(None, sensitive=True), "(unset)")

    def test_sensitive_value_masked(self):
        self.assertEqual(_mask_value("dapiSECRETtoken123", sensitive=True),
                         _SENSITIVE_MASK)

    def test_non_sensitive_value_shown(self):
        self.assertEqual(_mask_value("http://localhost:5000", sensitive=False),
                         "http://localhost:5000")


# ======================================================================
# Bool validation
# ======================================================================

class TestBoolValidation(unittest.TestCase):

    def setUp(self):
        self.spec = _SPEC_BY_NAME["YOLOX_MLFLOW_LOG_MODEL_ARTIFACTS"]
        self.assertEqual(self.spec.var_type, "bool")

    def test_valid_true_variants(self):
        for val in ("True", "TRUE", "true", "1", "ON", "YES"):
            result = _validate_one(self.spec, val)
            self.assertEqual(result["status"], "valid",
                             "Expected valid for {!r}".format(val))

    def test_valid_false_variants(self):
        for val in ("False", "FALSE", "false", "0", "OFF", "NO"):
            result = _validate_one(self.spec, val)
            self.assertEqual(result["status"], "valid",
                             "Expected valid for {!r}".format(val))

    def test_invalid_bool(self):
        for val in ("maybe", "2", "yess"):
            result = _validate_one(self.spec, val)
            self.assertEqual(result["status"], "invalid",
                             "Expected invalid for {!r}".format(val))

    def test_empty_string_bool_is_unset(self):
        """Empty string is treated as unset, not invalid."""
        result = _validate_one(self.spec, "")
        self.assertEqual(result["status"], "unset")

    def test_unset_bool(self):
        result = _validate_one(self.spec, None)
        self.assertEqual(result["status"], "unset")


# ======================================================================
# Int validation
# ======================================================================

class TestIntValidation(unittest.TestCase):

    def setUp(self):
        self.spec = _SPEC_BY_NAME["YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS"]
        self.assertEqual(self.spec.var_type, "int")

    def test_valid_int(self):
        result = _validate_one(self.spec, "30")
        self.assertEqual(result["status"], "valid")
        self.assertIn("30", result["message"])

    def test_valid_int_large(self):
        result = _validate_one(self.spec, "100")
        self.assertEqual(result["status"], "valid")

    def test_invalid_negative(self):
        result = _validate_one(self.spec, "-5")
        self.assertEqual(result["status"], "invalid")

    def test_invalid_zero(self):
        result = _validate_one(self.spec, "0")
        self.assertEqual(result["status"], "invalid")

    def test_invalid_non_numeric(self):
        result = _validate_one(self.spec, "abc")
        self.assertEqual(result["status"], "invalid")

    def test_invalid_float(self):
        result = _validate_one(self.spec, "3.14")
        self.assertEqual(result["status"], "invalid")


# ======================================================================
# JSON validation
# ======================================================================

class TestJsonValidation(unittest.TestCase):

    def setUp(self):
        self.spec = _SPEC_BY_NAME["MLFLOW_TAGS"]
        self.assertEqual(self.spec.var_type, "json")

    def test_valid_json_object(self):
        val = json.dumps({"release": "RC1", "version": "2.0"})
        result = _validate_one(self.spec, val)
        self.assertEqual(result["status"], "valid")
        self.assertIn("2 keys", result["message"])

    def test_valid_empty_object(self):
        result = _validate_one(self.spec, "{}")
        self.assertEqual(result["status"], "valid")

    def test_invalid_json_array(self):
        result = _validate_one(self.spec, "[1, 2, 3]")
        self.assertEqual(result["status"], "invalid")
        self.assertIn("dict", result["message"])

    def test_invalid_json_string(self):
        result = _validate_one(self.spec, '"hello"')
        self.assertEqual(result["status"], "invalid")

    def test_invalid_json_syntax(self):
        result = _validate_one(self.spec, "{bad json}")
        self.assertEqual(result["status"], "invalid")
        self.assertIn("Invalid JSON", result["message"])


# ======================================================================
# String / URI validation
# ======================================================================

class TestStrValidation(unittest.TestCase):

    def test_tracking_uri_valid(self):
        spec = _SPEC_BY_NAME["MLFLOW_TRACKING_URI"]
        result = _validate_one(spec, "http://localhost:5000")
        self.assertEqual(result["status"], "valid")

    def test_tracking_uri_databricks(self):
        spec = _SPEC_BY_NAME["MLFLOW_TRACKING_URI"]
        result = _validate_one(spec, "databricks")
        self.assertEqual(result["status"], "valid")
        self.assertIn("URI", result["message"])

    def test_tracking_uri_file_path(self):
        spec = _SPEC_BY_NAME["MLFLOW_TRACKING_URI"]
        result = _validate_one(spec, "/tmp/mlruns")
        self.assertEqual(result["status"], "valid")

    def test_experiment_name_plain_string(self):
        spec = _SPEC_BY_NAME["MLFLOW_EXPERIMENT_NAME"]
        result = _validate_one(spec, "my-experiment")
        self.assertEqual(result["status"], "valid")

    def test_run_id(self):
        spec = _SPEC_BY_NAME["MLFLOW_RUN_ID"]
        result = _validate_one(spec, "abc123def456")
        self.assertEqual(result["status"], "valid")


# ======================================================================
# Checklist generation
# ======================================================================

class TestChecklistGeneration(unittest.TestCase):

    def test_empty_env_all_unset(self):
        checklist = generate_env_checklist(env=_env())
        self.assertEqual(len(checklist), len(MLFLOW_ENV_SPEC))
        for item in checklist:
            self.assertEqual(item["status"], "unset")

    def test_full_valid_env(self):
        env = _env(
            MLFLOW_TRACKING_URI="http://localhost:5000",
            MLFLOW_EXPERIMENT_NAME="test-exp",
            YOLOX_MLFLOW_LOG_MODEL_ARTIFACTS="True",
            YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS="10",
            YOLOX_MLFLOW_FLATTEN_PARAMS="TRUE",
        )
        checklist = generate_env_checklist(env=env)
        statuses = {c["name"]: c["status"] for c in checklist}
        self.assertEqual(statuses["MLFLOW_TRACKING_URI"], "valid")
        self.assertEqual(statuses["MLFLOW_EXPERIMENT_NAME"], "valid")
        self.assertEqual(statuses["YOLOX_MLFLOW_LOG_MODEL_ARTIFACTS"], "valid")
        self.assertEqual(statuses["YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS"], "valid")

    def test_mixed_env(self):
        env = _env(
            MLFLOW_TRACKING_URI="http://localhost:5000",
            YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS="not_a_number",
        )
        checklist = generate_env_checklist(env=env)
        statuses = {c["name"]: c["status"] for c in checklist}
        self.assertEqual(statuses["MLFLOW_TRACKING_URI"], "valid")
        self.assertEqual(statuses["YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS"], "invalid")

    def test_sensitive_value_masked_in_checklist(self):
        env = _env(DATABRICKS_TOKEN="dapiSECRETTOKEN12345")
        checklist = generate_env_checklist(env=env)
        token_item = next(c for c in checklist
                          if c["name"] == "DATABRICKS_TOKEN")
        self.assertEqual(token_item["value"], _SENSITIVE_MASK)
        self.assertNotIn("SECRETTOKEN", token_item["value"])


# ======================================================================
# validate_env_config
# ======================================================================

class TestValidateEnvConfig(unittest.TestCase):

    def test_empty_env_is_ok(self):
        """All vars are optional, so empty env should pass."""
        ok, checklist = validate_env_config(env=_env())
        self.assertTrue(ok)

    def test_all_valid_is_ok(self):
        env = _env(
            MLFLOW_TRACKING_URI="http://localhost:5000",
            MLFLOW_EXPERIMENT_NAME="exp",
            YOLOX_MLFLOW_LOG_MODEL_ARTIFACTS="True",
            YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS="15",
            MLFLOW_TAGS='{"a": "b"}',
        )
        ok, _ = validate_env_config(env=env)
        self.assertTrue(ok)

    def test_invalid_int_fails(self):
        env = _env(YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS="abc")
        ok, checklist = validate_env_config(env=env)
        self.assertFalse(ok)
        bad = [c for c in checklist if c["status"] == "invalid"]
        self.assertEqual(len(bad), 1)
        self.assertEqual(bad[0]["name"], "YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS")

    def test_invalid_bool_fails(self):
        env = _env(MLFLOW_NESTED_RUN="banana")
        ok, _ = validate_env_config(env=env)
        self.assertFalse(ok)

    def test_invalid_json_fails(self):
        env = _env(MLFLOW_TAGS="not json at all")
        ok, _ = validate_env_config(env=env)
        self.assertFalse(ok)

    def test_multiple_invalid(self):
        env = _env(
            YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS="-1",
            MLFLOW_NESTED_RUN="banana",
            MLFLOW_TAGS="[array]",
        )
        ok, checklist = validate_env_config(env=env)
        self.assertFalse(ok)
        bad = [c for c in checklist if c["status"] == "invalid"]
        self.assertEqual(len(bad), 3)


# ======================================================================
# Template generation
# ======================================================================

class TestEnvTemplate(unittest.TestCase):

    def test_template_is_string(self):
        tpl = generate_env_template()
        self.assertIsInstance(tpl, str)

    def test_template_contains_all_vars(self):
        tpl = generate_env_template()
        for spec in MLFLOW_ENV_SPEC:
            self.assertIn(spec.name, tpl,
                          "Template missing {}".format(spec.name))

    def test_template_no_real_tokens(self):
        tpl = generate_env_template()
        # Ensure no real-looking tokens leak
        self.assertNotIn("dapi", tpl.replace("<your_databricks-token>", ""))
        self.assertNotIn("dapixx", tpl)

    def test_template_sensitive_has_placeholder(self):
        tpl = generate_env_template()
        self.assertIn("<your_databricks-token>", tpl)

    def test_template_without_databricks(self):
        tpl = generate_env_template(include_databricks=False)
        self.assertNotIn("DATABRICKS_HOST", tpl)
        self.assertNotIn("DATABRICKS_TOKEN", tpl)

    def test_template_with_databricks(self):
        tpl = generate_env_template(include_databricks=True)
        self.assertIn("DATABRICKS_HOST", tpl)
        self.assertIn("DATABRICKS_TOKEN", tpl)

    def test_template_has_defaults(self):
        tpl = generate_env_template()
        # YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS has default "30"
        self.assertIn('"30"', tpl)

    def test_template_has_comments(self):
        tpl = generate_env_template()
        self.assertIn("#", tpl)
        self.assertIn("MLflow", tpl)


# ======================================================================
# Print report
# ======================================================================

class TestPrintReport(unittest.TestCase):

    def test_report_is_string(self):
        report = print_env_report(env=_env())
        self.assertIsInstance(report, str)

    def test_report_contains_header(self):
        report = print_env_report(env=_env())
        self.assertIn("Checklist", report)

    def test_report_all_pass(self):
        report = print_env_report(env=_env())
        self.assertIn("ALL CHECKS PASSED", report)

    def test_report_shows_failure(self):
        env = _env(YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS="abc")
        report = print_env_report(env=env)
        self.assertIn("FAILED", report)
        self.assertIn("abc", report)

    def test_report_masks_sensitive(self):
        env = _env(DATABRICKS_TOKEN="dapiSUPERSECRET999")
        report = print_env_report(env=env)
        self.assertNotIn("SUPERSECRET", report)
        self.assertIn(_SENSITIVE_MASK, report)

    def test_report_show_all_false(self):
        """With show_all=False, unset optional vars are hidden."""
        report_full = print_env_report(env=_env(), show_all=True)
        report_short = print_env_report(env=_env(), show_all=False)
        # Short report should be shorter (many vars are unset + optional)
        self.assertLess(len(report_short), len(report_full))

    def test_report_contains_categories(self):
        report = print_env_report(env=_env())
        self.assertIn("MLflow Connection", report)
        self.assertIn("Databricks", report)
        self.assertIn("YOLOX MLflow Options", report)


# ======================================================================
# Edge cases
# ======================================================================

class TestEdgeCases(unittest.TestCase):

    def test_empty_string_value_treated_as_unset(self):
        """An env var set to empty string should behave like unset."""
        env = _env(MLFLOW_TRACKING_URI="")
        checklist = generate_env_checklist(env=env)
        item = next(c for c in checklist
                    if c["name"] == "MLFLOW_TRACKING_URI")
        self.assertEqual(item["status"], "unset")

    def test_whitespace_bool_is_invalid(self):
        spec = _SPEC_BY_NAME["MLFLOW_NESTED_RUN"]
        result = _validate_one(spec, "   ")
        self.assertEqual(result["status"], "invalid")

    def test_int_with_leading_whitespace(self):
        """int() strips whitespace, so ' 10 ' should be valid."""
        spec = _SPEC_BY_NAME["YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS"]
        result = _validate_one(spec, " 10 ")
        self.assertEqual(result["status"], "valid")

    def test_json_with_unicode(self):
        spec = _SPEC_BY_NAME["MLFLOW_TAGS"]
        val = json.dumps({"key": "value with unicode: \u00e9\u00e8"})
        result = _validate_one(spec, val)
        self.assertEqual(result["status"], "valid")


# ======================================================================
# MlflowLogger static methods (without importing mlflow)
# ======================================================================

class TestMlflowLoggerStaticMethods(unittest.TestCase):
    """Test the static helpers on MlflowLogger that do NOT need mlflow."""

    def test_validate_env_delegates(self):
        from yolox.utils.mlflow_logger import MlflowLogger
        ok, checklist = MlflowLogger.validate_env(env=_env())
        self.assertTrue(ok)
        self.assertEqual(len(checklist), len(MLFLOW_ENV_SPEC))

    def test_env_checklist_delegates(self):
        from yolox.utils.mlflow_logger import MlflowLogger
        env = _env(MLFLOW_TRACKING_URI="http://127.0.0.1:5000")
        checklist = MlflowLogger.env_checklist(env=env)
        item = next(c for c in checklist
                    if c["name"] == "MLFLOW_TRACKING_URI")
        self.assertEqual(item["status"], "valid")

    def test_env_report_delegates(self):
        from yolox.utils.mlflow_logger import MlflowLogger
        report = MlflowLogger.env_report(env=_env())
        self.assertIn("Checklist", report)


if __name__ == "__main__":
    unittest.main()
