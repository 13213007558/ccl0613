#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

"""
Tests for the CLI documentation generator (tools/generate_cli_docs.py).

These tests require **no GPU, no torch, no cv2** — only the Python standard
library.  They validate:

1. AST extraction logic produces correct metadata from known source.
2. Markdown rendering is stable (deterministic output).
3. Full generation covers all 5 expected tool scripts.
4. ``--check`` mode detects stale / out-of-date documentation.
"""

import ast
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

# Make the generator importable regardless of CWD
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(_REPO_ROOT, "tools"))

import generate_cli_docs as gen  # noqa: E402


class TestASTExtraction(unittest.TestCase):
    """Verify that the AST-based argument extractor handles various
    argparse patterns correctly.
    """

    SAMPLE_SOURCE = textwrap.dedent("""\
        import argparse

        def make_parser():
            parser = argparse.ArgumentParser("test parser")
            parser.add_argument("positional", help="a positional arg")
            parser.add_argument("-n", "--name", type=str, default="yolox",
                                help="model name")
            parser.add_argument("--flag", action="store_true",
                                help="a boolean flag")
            parser.add_argument("-b", "--batch-size", type=int, default=32,
                                help="batch size")
            parser.add_argument("--cache", type=str, nargs="?", const="ram",
                                help="caching mode")
            parser.add_argument("--dynamic", action="store_true",
                                help="dynamic shape")
            parser.add_argument(
                "opts",
                help="Modify config options",
                default=None,
                nargs=argparse.REMAINDER,
            )
            return parser
    """)

    def setUp(self):
        self.actions = gen._extract_actions_from_make_parser(self.SAMPLE_SOURCE)

    def test_finds_all_arguments(self):
        self.assertEqual(len(self.actions), 7)

    def test_positional_argument(self):
        pos = self.actions[0]
        self.assertEqual(pos["option_strings"], ["positional"])
        self.assertEqual(pos["help"], "a positional arg")

    def test_short_and_long_flags(self):
        name = self.actions[1]
        self.assertIn("-n", name["option_strings"])
        self.assertIn("--name", name["option_strings"])
        self.assertEqual(name["type"], "str")
        self.assertEqual(name["default"], "yolox")

    def test_store_true_action(self):
        flag = self.actions[2]
        self.assertEqual(flag["action"], "store_true")
        self.assertEqual(flag["help"], "a boolean flag")

    def test_int_type(self):
        batch = self.actions[3]
        self.assertEqual(batch["type"], "int")
        self.assertEqual(batch["default"], "32")

    def test_nargs_question_mark(self):
        cache = self.actions[4]
        self.assertEqual(cache["nargs"], "?")
        self.assertEqual(cache["const"], "ram")

    def test_store_true_no_explicit_default(self):
        """store_true with no explicit default kwarg."""
        dynamic = self.actions[5]
        self.assertEqual(dynamic["action"], "store_true")
        self.assertIsNone(dynamic["default"])

    def test_remainder_nargs(self):
        opts = self.actions[6]
        self.assertEqual(opts["nargs"], "argparse.REMAINDER")

    def test_no_make_parser_returns_empty(self):
        source = "def foo(): pass\n"
        result = gen._extract_actions_from_make_parser(source)
        self.assertEqual(result, [])


class TestMarkdownRendering(unittest.TestCase):
    """Verify Markdown table generation produces correct, stable output."""

    def _make_action(self, **kwargs):
        defaults = {
            "option_strings": [],
            "type": None,
            "default": None,
            "action": None,
            "help": None,
            "nargs": None,
            "const": None,
            "choices": None,
        }
        defaults.update(kwargs)
        return defaults

    def test_flag_type_rendering(self):
        action = self._make_action(
            option_strings=["--fp16"],
            action="store_true",
            help="use fp16",
        )
        self.assertEqual(gen._format_type(action), "flag")
        self.assertEqual(gen._format_default(action), "``False``")

    def test_int_type_rendering(self):
        action = self._make_action(
            option_strings=["-b", "--batch-size"],
            type="int",
            default="64",
            help="batch size",
        )
        self.assertEqual(gen._format_type(action), "``int``")
        self.assertEqual(gen._format_default(action), "``64``")

    def test_positional_rendering(self):
        action = self._make_action(
            option_strings=["demo"],
            type="str",
            default="image",
            help="demo type",
        )
        self.assertTrue(gen._is_positional(action))
        self.assertEqual(gen._format_flag(action), "``demo``")

    def test_none_default_shows_dash(self):
        action = self._make_action(
            option_strings=["--ckpt"],
            type="str",
            default=None,
        )
        self.assertEqual(gen._format_default(action), "-")

    def test_string_none_shows_dash(self):
        action = self._make_action(
            option_strings=["--ckpt"],
            type="str",
            default="None",
        )
        self.assertEqual(gen._format_default(action), "-")

    def test_pipe_escaping(self):
        self.assertEqual(gen._escape_md("a|b"), "a\\|b")

    def test_table_has_header(self):
        actions = [
            self._make_action(
                option_strings=["--name"], type="str", help="name"
            ),
        ]
        table = gen._actions_to_table(actions)
        self.assertIn("| Flag |", table)
        self.assertIn("|------|", table)

    def test_stable_output(self):
        """Generating the same input twice must produce identical output."""
        actions = [
            self._make_action(
                option_strings=["-n", "--name"], type="str",
                default="yolox", help="model name",
            ),
            self._make_action(
                option_strings=["--fp16"], action="store_true",
                help="fp16",
            ),
        ]
        t1 = gen._actions_to_table(actions)
        t2 = gen._actions_to_table(actions)
        self.assertEqual(t1, t2)


class TestFullGeneration(unittest.TestCase):
    """End-to-end tests that generate the full doc from the real repo."""

    def test_generates_all_tools(self):
        doc = gen.generate_full_doc(_REPO_ROOT)
        self.assertIn("tools/train.py", doc)
        self.assertIn("tools/eval.py", doc)
        self.assertIn("tools/demo.py", doc)
        self.assertIn("tools/export_onnx.py", doc)
        self.assertIn("tools/export_torchscript.py", doc)

    def test_doc_starts_with_comment(self):
        doc = gen.generate_full_doc(_REPO_ROOT)
        self.assertTrue(doc.startswith("<!--"))

    def test_doc_contains_cli_reference_heading(self):
        doc = gen.generate_full_doc(_REPO_ROOT)
        self.assertIn("# CLI Reference", doc)

    def test_doc_is_deterministic(self):
        doc1 = gen.generate_full_doc(_REPO_ROOT)
        doc2 = gen.generate_full_doc(_REPO_ROOT)
        self.assertEqual(doc1, doc2)

    def test_known_args_present(self):
        """Spot-check that well-known arguments appear in the doc."""
        doc = gen.generate_full_doc(_REPO_ROOT)
        # train.py
        self.assertIn("--batch-size", doc)
        self.assertIn("--fp16", doc)
        self.assertIn("--resume", doc)
        # eval.py
        self.assertIn("--conf", doc)
        self.assertIn("--nms", doc)
        # demo.py
        self.assertIn("--camid", doc)
        self.assertIn("--save_result", doc)
        # export_onnx.py
        self.assertIn("--opset", doc)
        self.assertIn("--dynamic", doc)
        # export_torchscript.py
        self.assertIn("--decode_in_inference", doc)


class TestCheckMode(unittest.TestCase):
    """Verify the --check flag works correctly for CI usage."""

    def test_check_detects_missing_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            result = subprocess.run(
                [
                    sys.executable,
                    os.path.join(_REPO_ROOT, "tools", "generate_cli_docs.py"),
                    "--root", _REPO_ROOT,
                    "--output", os.path.join(tmpdir, "nonexistent.md"),
                    "--check",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("does not exist", result.stderr)

    def test_check_passes_on_fresh_doc(self):
        """Generate a doc, then verify --check passes on it."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output = os.path.join(tmpdir, "cli_reference.md")
            # Generate
            subprocess.run(
                [
                    sys.executable,
                    os.path.join(_REPO_ROOT, "tools", "generate_cli_docs.py"),
                    "--root", _REPO_ROOT,
                    "--output", output,
                ],
                check=True,
                capture_output=True,
            )
            # Check
            result = subprocess.run(
                [
                    sys.executable,
                    os.path.join(_REPO_ROOT, "tools", "generate_cli_docs.py"),
                    "--root", _REPO_ROOT,
                    "--output", output,
                    "--check",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0)

    def test_check_fails_on_modified_doc(self):
        """Generate a doc, modify it, then verify --check fails."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output = os.path.join(tmpdir, "cli_reference.md")
            # Generate
            subprocess.run(
                [
                    sys.executable,
                    os.path.join(_REPO_ROOT, "tools", "generate_cli_docs.py"),
                    "--root", _REPO_ROOT,
                    "--output", output,
                ],
                check=True,
                capture_output=True,
            )
            # Tamper
            with open(output, "a") as f:
                f.write("\n# tampered\n")
            # Check should fail
            result = subprocess.run(
                [
                    sys.executable,
                    os.path.join(_REPO_ROOT, "tools", "generate_cli_docs.py"),
                    "--root", _REPO_ROOT,
                    "--output", output,
                    "--check",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("out of date", result.stderr)


class TestNoGPURequired(unittest.TestCase):
    """Confirm the generator does not import torch or require CUDA."""

    def test_no_torch_import(self):
        """The generator module itself must not import torch."""
        # generate_cli_docs only uses stdlib (ast, argparse, os, sys, difflib, pathlib)
        # so torch should never appear in its own namespace.
        self.assertNotIn("torch", dir(gen),
                         "generate_cli_docs should not import torch")

    def test_runs_without_cuda(self):
        """Generation should work even if CUDA is unavailable."""
        # This test is running right now without GPU — its existence is the proof.
        doc = gen.generate_full_doc(_REPO_ROOT)
        self.assertGreater(len(doc), 1000)


if __name__ == "__main__":
    unittest.main()
