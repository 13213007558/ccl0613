#!/usr/bin/env python3
# Copyright (c) Megvii, Inc. and its affiliates.

"""Tests for WandbLogger CLI parameter introspection, parsing, and doc sync.

All tests run **offline** — no real wandb account or network access is needed.
"""

import inspect
import os
import sys
import unittest

from yolox.utils.logger import WandbLogger


class TestGetWandbParamsInfo(unittest.TestCase):
    """Verify that get_wandb_params_info() reflects __init__ accurately."""

    def test_returns_dict(self):
        info = WandbLogger.get_wandb_params_info()
        self.assertIsInstance(info, dict)
        self.assertGreater(len(info), 0)

    def test_all_keys_have_wandb_prefix(self):
        info = WandbLogger.get_wandb_params_info()
        for key in info:
            self.assertTrue(key.startswith("wandb-"), f"Key {key!r} missing wandb- prefix")

    def test_expected_params_present(self):
        info = WandbLogger.get_wandb_params_info()
        expected = {
            "wandb-project",
            "wandb-name",
            "wandb-id",
            "wandb-entity",
            "wandb-save_dir",
            "wandb-num_eval_images",
            "wandb-log_checkpoints",
        }
        self.assertEqual(expected, set(info.keys()))

    def test_non_cli_params_excluded(self):
        info = WandbLogger.get_wandb_params_info()
        self.assertNotIn("wandb-config", info)
        self.assertNotIn("wandb-val_dataset", info)
        self.assertNotIn("wandb-self", info)

    def test_defaults_match_signature(self):
        info = WandbLogger.get_wandb_params_info()
        sig = inspect.signature(WandbLogger.__init__)
        for cli_key, meta in info.items():
            param_name = cli_key[len("wandb-"):]
            param = sig.parameters[param_name]
            self.assertEqual(meta["default"], param.default)

    def test_info_has_default_and_type(self):
        info = WandbLogger.get_wandb_params_info()
        for cli_key, meta in info.items():
            self.assertIn("default", meta, f"{cli_key} missing 'default'")
            self.assertIn("type", meta, f"{cli_key} missing 'type'")


class TestParseWandbOpts(unittest.TestCase):
    """Verify parse_wandb_opts() correctly parses and validates opts lists."""

    def test_empty_opts(self):
        parsed, unknown = WandbLogger.parse_wandb_opts([])
        self.assertEqual(parsed, {})
        self.assertEqual(unknown, [])

    def test_none_opts(self):
        parsed, unknown = WandbLogger.parse_wandb_opts(None)
        self.assertEqual(parsed, {})
        self.assertEqual(unknown, [])

    def test_basic_parsing(self):
        opts = ["wandb-project", "my-project", "wandb-name", "my-run"]
        parsed, unknown = WandbLogger.parse_wandb_opts(opts)
        self.assertEqual(parsed, {"project": "my-project", "name": "my-run"})
        self.assertEqual(unknown, [])

    def test_int_auto_cast(self):
        opts = ["wandb-num_eval_images", "50"]
        parsed, unknown = WandbLogger.parse_wandb_opts(opts)
        self.assertEqual(parsed, {"num_eval_images": 50})
        self.assertIsInstance(parsed["num_eval_images"], int)

    def test_string_not_cast(self):
        opts = ["wandb-log_checkpoints", "true"]
        parsed, unknown = WandbLogger.parse_wandb_opts(opts)
        self.assertEqual(parsed, {"log_checkpoints": "true"})
        self.assertIsInstance(parsed["log_checkpoints"], str)

    def test_unknown_keys_detected(self):
        opts = ["wandb-project", "p", "wandb-tags", "tag1", "wandb-group", "g1"]
        parsed, unknown = WandbLogger.parse_wandb_opts(opts)
        self.assertEqual(parsed["project"], "p")
        self.assertEqual(parsed["tags"], "tag1")
        self.assertEqual(parsed["group"], "g1")
        self.assertIn("wandb-tags", unknown)
        self.assertIn("wandb-group", unknown)

    def test_non_wandb_keys_ignored(self):
        opts = ["max_epoch", "100", "wandb-project", "p", "basic_lr", "0.01"]
        parsed, unknown = WandbLogger.parse_wandb_opts(opts)
        self.assertEqual(parsed, {"project": "p"})
        self.assertEqual(unknown, [])

    def test_prefix_stripped(self):
        opts = ["wandb-entity", "my-team"]
        parsed, unknown = WandbLogger.parse_wandb_opts(opts)
        self.assertEqual(parsed, {"entity": "my-team"})
        # Make sure "wandb-" prefix is gone from key
        self.assertNotIn("wandb-entity", parsed)

    def test_all_recognised_params_parse_cleanly(self):
        """Every recognised param should parse without being flagged unknown."""
        info = WandbLogger.get_wandb_params_info()
        opts = []
        for cli_key in sorted(info):
            opts.extend([cli_key, "dummy_value"])
        parsed, unknown = WandbLogger.parse_wandb_opts(opts)
        self.assertEqual(unknown, [])
        self.assertEqual(len(parsed), len(info))


class TestDocSync(unittest.TestCase):
    """Ensure documentation files mention all recognised wandb- parameters."""

    REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

    def _check_doc(self, relpath):
        filepath = os.path.join(self.REPO_ROOT, relpath)
        if not os.path.exists(filepath):
            self.skipTest(f"{relpath} not found")
        with open(filepath, "r") as f:
            content = f.read()
        info = WandbLogger.get_wandb_params_info()
        missing = [k for k in sorted(info) if k not in content]
        self.assertEqual(
            missing, [],
            f"{relpath} is missing wandb params: {missing}. "
            f"Run `python tools/check_wandb_params.py --format markdown` "
            f"to generate the up-to-date snippet.",
        )

    def test_quick_run_md_in_sync(self):
        self._check_doc("docs/quick_run.md")

    def test_readme_md_in_sync(self):
        self._check_doc("README.md")

    def test_logger_py_docstring_in_sync(self):
        """The __init__ docstring itself must mention all params."""
        info = WandbLogger.get_wandb_params_info()
        docstring = WandbLogger.__init__.__doc__
        self.assertIsNotNone(docstring)
        missing = [k for k in sorted(info) if k not in docstring]
        self.assertEqual(
            missing, [],
            f"WandbLogger.__init__ docstring missing: {missing}",
        )


class TestCheckWandbParamsScript(unittest.TestCase):
    """Verify the CLI helper script works offline."""

    REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    SCRIPT = os.path.join(REPO_ROOT, "tools", "check_wandb_params.py")

    @staticmethod
    def _python():
        return sys.executable

    def _run_script(self, *extra_args, **kwargs):
        """Run the check_wandb_params.py script with PYTHONPATH set."""
        import subprocess
        env = os.environ.copy()
        env["PYTHONPATH"] = self.REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
        return subprocess.run(
            [self._python(), self.SCRIPT, *extra_args],
            capture_output=True, text=True,
            cwd=self.REPO_ROOT,
            env=env,
            **kwargs,
        )

    def test_script_exists(self):
        self.assertTrue(os.path.exists(self.SCRIPT))

    def test_table_output(self):
        result = self._run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("wandb-project", result.stdout)
        self.assertIn("wandb-entity", result.stdout)

    def test_markdown_output(self):
        result = self._run_script("--format", "markdown")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("```shell", result.stdout)
        self.assertIn("wandb-project", result.stdout)

    def test_check_passes_on_current_docs(self):
        result = self._run_script("--check", "docs/quick_run.md")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK", result.stdout)

    def test_check_fails_on_empty_file(self):
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("# empty doc\n")
            tmpfile = f.name
        try:
            result = self._run_script("--check", tmpfile)
            self.assertEqual(result.returncode, 1)
            self.assertIn("OUT OF SYNC", result.stderr)
        finally:
            os.unlink(tmpfile)


if __name__ == "__main__":
    unittest.main()
