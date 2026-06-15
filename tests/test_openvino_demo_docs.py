#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

"""Tests for OpenVINO Python demo documentation.

All tests use Python's AST module to inspect ``openvino_inference.py``
without importing it, so neither OpenVINO nor any other heavy dependency
needs to be installed.
"""

import ast
import os
import sys
import unittest

# Allow running from repository root without installing the package.
sys.path.insert(
    0,
    os.path.join(os.path.dirname(__file__), os.pardir, "demo", "OpenVINO", "python"),
)

import doc_tools  # noqa: E402

DEMO_SCRIPT = os.path.join(
    os.path.dirname(__file__), os.pardir, "demo", "OpenVINO", "python", "openvino_inference.py"
)
README = os.path.join(
    os.path.dirname(__file__), os.pardir, "demo", "OpenVINO", "python", "README.md"
)


class TestArgExtraction(unittest.TestCase):
    """Verify that doc_tools.extract_args correctly parses argparse calls."""

    def setUp(self):
        self.args = doc_tools.extract_args(DEMO_SCRIPT)
        self.by_dest = {a["dest"]: a for a in self.args}

    # -- completeness -------------------------------------------------------

    def test_finds_all_non_help_args(self):
        expected = {"model", "input", "output_dir", "score_thr", "device", "labels", "number_top"}
        found = {a["dest"] for a in self.args if not a["is_help"]}
        self.assertEqual(expected, found)

    def test_finds_help_action(self):
        help_args = [a for a in self.args if a["is_help"]]
        self.assertEqual(len(help_args), 1)

    # -- required flags -----------------------------------------------------

    def test_model_is_required(self):
        self.assertTrue(self.by_dest["model"]["required"])

    def test_input_is_required(self):
        self.assertTrue(self.by_dest["input"]["required"])

    def test_optional_args_are_not_required(self):
        for dest in ("output_dir", "score_thr", "device", "labels", "number_top"):
            with self.subTest(dest=dest):
                self.assertFalse(self.by_dest[dest]["required"])

    # -- default values -----------------------------------------------------

    def test_output_dir_default(self):
        self.assertEqual(self.by_dest["output_dir"]["default"], "demo_output")

    def test_score_thr_default(self):
        self.assertAlmostEqual(self.by_dest["score_thr"]["default"], 0.3)

    def test_device_default(self):
        self.assertEqual(self.by_dest["device"]["default"], "CPU")

    def test_number_top_default(self):
        self.assertEqual(self.by_dest["number_top"]["default"], 10)

    def test_labels_default_is_none(self):
        self.assertIsNone(self.by_dest["labels"]["default"])

    # -- types --------------------------------------------------------------

    def test_types(self):
        cases = {
            "model": "str",
            "input": "str",
            "output_dir": "str",
            "score_thr": "float",
            "device": "str",
            "labels": "str",
            "number_top": "int",
        }
        for dest, expected_type in cases.items():
            with self.subTest(dest=dest):
                self.assertEqual(self.by_dest[dest]["type"], expected_type)

    # -- flags --------------------------------------------------------------

    def test_short_and_long_flags(self):
        cases = {
            "model": {"-m", "--model"},
            "input": {"-i", "--input"},
            "output_dir": {"-o", "--output_dir"},
            "score_thr": {"-s", "--score_thr"},
            "device": {"-d", "--device"},
            "number_top": {"-nt", "--number_top"},
        }
        for dest, expected_flags in cases.items():
            with self.subTest(dest=dest):
                self.assertEqual(set(self.by_dest[dest]["flags"]), expected_flags)

    def test_labels_has_long_flag_only(self):
        self.assertEqual(self.by_dest["labels"]["flags"], ["--labels"])


class TestMarkdownGeneration(unittest.TestCase):
    """Verify that the Markdown table is well-formed."""

    def setUp(self):
        self.args = doc_tools.extract_args(DEMO_SCRIPT)
        self.table = doc_tools.generate_param_table(self.args)

    def test_header_row_present(self):
        self.assertIn("| Argument | Required | Default | Description |", self.table)

    def test_one_data_row_per_arg(self):
        # Total rows = 1 header + 1 separator + N data rows
        data_rows = [line for line in self.table.splitlines() if line.startswith("|") and "---" not in line]
        # data_rows includes header + data, so len should be len(args) + 1
        self.assertEqual(len(data_rows), len(self.args) + 1)

    def test_required_args_marked_yes(self):
        for arg in self.args:
            if arg["required"] and not arg["is_help"]:
                flag = arg["flags"][0]
                # Find the row containing this flag
                for line in self.table.splitlines():
                    if flag in line:
                        self.assertIn("| Yes |", line)
                        break

    def test_no_newlines_inside_rows(self):
        for line in self.table.splitlines():
            if line.startswith("|"):
                # Each row should have consistent number of pipes
                self.assertGreaterEqual(line.count("|"), 5)


class TestReadmeConsistency(unittest.TestCase):
    """Validate that README.md documents every argument from openvino_inference.py.

    These tests do NOT require OpenVINO or any inference runtime.
    """

    def setUp(self):
        self.args = doc_tools.extract_args(DEMO_SCRIPT)
        with open(README) as f:
            self.readme_content = f.read()

    def test_all_args_documented(self):
        errors = doc_tools.check_readme(README, self.args)
        self.assertEqual(errors, [], "\n".join(errors))

    def test_each_flag_appears_in_readme(self):
        """Every individual flag string should appear somewhere in the README."""
        for arg in self.args:
            if arg["is_help"]:
                continue
            for flag in arg["flags"]:
                with self.subTest(flag=flag):
                    self.assertIn(
                        flag,
                        self.readme_content,
                        f"Flag '{flag}' (dest={arg['dest']}) not found in README.md",
                    )

    def test_param_table_markers_present(self):
        """The auto-generated parameter table section should be delimited by markers."""
        self.assertIn(doc_tools._BEGIN_MARKER, self.readme_content)
        self.assertIn(doc_tools._END_MARKER, self.readme_content)

    def test_param_table_between_markers(self):
        """There should be a Markdown table between the markers."""
        begin = self.readme_content.index(doc_tools._BEGIN_MARKER)
        end = self.readme_content.index(doc_tools._END_MARKER)
        section = self.readme_content[begin:end]
        self.assertIn("| Argument |", section)


class TestSourceSanityChecks(unittest.TestCase):
    """Lightweight AST checks on the script source itself (no imports needed)."""

    def setUp(self):
        with open(DEMO_SCRIPT) as f:
            self.source = f.read()
        self.tree = ast.parse(self.source)

    def test_parse_args_function_exists(self):
        names = [n.name for n in ast.walk(self.tree) if isinstance(n, ast.FunctionDef)]
        self.assertIn("parse_args", names)

    def test_main_function_exists(self):
        names = [n.name for n in ast.walk(self.tree) if isinstance(n, ast.FunctionDef)]
        self.assertIn("main", names)

    def test_argparse_import_present(self):
        imports = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                imports.extend(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.append(node.module or "")
        self.assertIn("argparse", imports)


if __name__ == "__main__":
    unittest.main()
