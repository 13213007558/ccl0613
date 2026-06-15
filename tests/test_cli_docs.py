#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

import subprocess
import sys
import unittest
from pathlib import Path

from tools.gen_cli_docs import SCRIPTS, check_all, generate_all

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_CLI_DIR = REPO_ROOT / "docs" / "cli"


class TestCLIDocs(unittest.TestCase):
    """GPU-free checks for the auto-generated CLI reference docs.

    These never import torch (the generator is stdlib-only), so they run on CPU
    in any environment, including the docs build environment.
    """

    def test_docs_up_to_date(self):
        # check_all() prints a unified diff for any stale file.
        stale = check_all()
        self.assertEqual(
            stale, [],
            msg="docs/cli/*.md is stale; run `python tools/gen_cli_docs.py`.",
        )

    def test_all_scripts_covered(self):
        for _, out_name in SCRIPTS:
            path = DOCS_CLI_DIR / out_name
            self.assertTrue(path.exists(), "missing generated doc: {}".format(path))
            self.assertGreater(len(path.read_text(encoding="utf-8").strip()), 0)

    def test_expected_args_present(self):
        docs = {path.name: content for path, content in generate_all().items()}
        self.assertIn("--batch-size", docs["train.md"])
        self.assertIn("`opts`", docs["train.md"])
        self.assertIn("`demo`", docs["demo.md"])
        self.assertIn("--device", docs["demo.md"])
        self.assertIn("--conf", docs["eval.md"])
        self.assertIn("--opset", docs["export_onnx.md"])
        self.assertIn("--output-name", docs["export_torchscript.md"])

    def test_generator_imports_no_torch(self):
        # Importing the generator must not drag in torch: proves the verification
        # path needs no GPU / deep-learning dependencies.
        code = (
            "import sys\n"
            "import tools.gen_cli_docs  # noqa: F401\n"
            "loaded = sorted(m for m in sys.modules if m.split('.')[0] == 'torch')\n"
            "assert not loaded, loaded\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
