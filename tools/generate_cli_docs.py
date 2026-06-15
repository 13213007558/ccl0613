#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

"""
Generate CLI argument documentation from YOLOX tool scripts.

This script uses AST (Abstract Syntax Tree) parsing to extract argparse
argument definitions from tool scripts **without importing them**.

Key properties:
  - No GPU, torch, cv2, or any other runtime dependency required.
  - Deterministic / stable output: same source => same doc, every time.
  - Safe to run in minimal CI environments.

Usage::

    # Generate docs (default output: docs/cli_reference.md)
    python tools/generate_cli_docs.py

    # Write to a custom path
    python tools/generate_cli_docs.py --output docs/cli_reference.md

    # Check mode: exit 0 if docs are up-to-date, exit 1 otherwise
    python tools/generate_cli_docs.py --check

    # Use a different repo root
    python tools/generate_cli_docs.py --root /path/to/yolox
"""

import argparse
import ast
import difflib
import os
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Tool specifications – order here determines order in the generated doc.
# ---------------------------------------------------------------------------

TOOL_SPECS = [
    {
        "path": "tools/train.py",
        "title": "Training (``tools/train.py``)",
        "description": "Train a YOLOX model with distributed / multi-node support.",
    },
    {
        "path": "tools/eval.py",
        "title": "Evaluation (``tools/eval.py``)",
        "description": "Evaluate a trained YOLOX model on COCO or custom dataset.",
    },
    {
        "path": "tools/demo.py",
        "title": "Demo (``tools/demo.py``)",
        "description": "Run YOLOX inference on images, video files, or a webcam stream.",
    },
    {
        "path": "tools/export_onnx.py",
        "title": "Export ONNX (``tools/export_onnx.py``)",
        "description": "Export a trained YOLOX model to ONNX format for deployment.",
    },
    {
        "path": "tools/export_torchscript.py",
        "title": "Export TorchScript (``tools/export_torchscript.py``)",
        "description": "Export a trained YOLOX model to TorchScript format.",
    },
]


# ---------------------------------------------------------------------------
# AST helpers
# ---------------------------------------------------------------------------


def _ast_literal(node):
    """Return a human-readable string for an AST literal node, or *None*.

    String values are returned **without** surrounding quotes so that
    ``action="store_true"`` yields ``store_true``, not ``'store_true'``.
    Use :func:`_ast_repr` if you need the ``repr()`` form.
    """
    if node is None:
        return None

    # Python 3.8+
    if isinstance(node, ast.Constant):
        if node.value is None:
            return None
        if isinstance(node.value, str):
            return node.value  # no quotes
        return repr(node.value)

    # Python 3.7 compat (removed in 3.12+)
    _ast_Str = getattr(ast, "Str", None)
    _ast_Num = getattr(ast, "Num", None)
    _ast_NameConstant = getattr(ast, "NameConstant", None)

    if _ast_Str is not None and isinstance(node, _ast_Str):
        return node.s  # no quotes
    if _ast_Num is not None and isinstance(node, _ast_Num):
        return repr(node.n)
    if _ast_NameConstant is not None and isinstance(node, _ast_NameConstant):
        if node.value is None:
            return None
        return repr(node.value)

    # argparse.REMAINDER etc.
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name):
            return f"{node.value.id}.{node.attr}"

    if isinstance(node, ast.Name):
        return node.id

    return None


def _extract_actions_from_make_parser(source_code):
    """Parse *source_code* and extract argparse action metadata from
    the ``make_parser()`` function body.

    Returns a list of dicts, one per ``add_argument`` call, preserving
    the order they appear in source.
    """
    tree = ast.parse(source_code)

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "make_parser":
            return _collect_add_argument_calls(node)

    return []


def _collect_add_argument_calls(func_node):
    """Walk *func_node* and collect metadata for every
    ``parser.add_argument(...)`` call.
    """
    actions = []

    for node in ast.walk(func_node):
        if not isinstance(node, ast.Call):
            continue

        # Match: parser.add_argument(...)
        if not (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
        ):
            continue

        # Positional args → option strings
        option_strings = []
        for arg in node.args:
            val = _ast_literal(arg)
            if val is not None:
                option_strings.append(val)

        # Keyword args → type, default, help, action, nargs, const, choices
        kw = {k.arg: k.value for k in node.keywords if k.arg is not None}

        type_str = None
        if "type" in kw:
            type_str = _ast_literal(kw["type"])
            # Clean up builtins: "int" not "builtins.int"
            if type_str and "." in type_str:
                type_str = type_str.rsplit(".", 1)[-1]

        default_raw = _ast_literal(kw.get("default"))
        action_raw = _ast_literal(kw.get("action"))
        help_raw = _ast_literal(kw.get("help"))
        nargs_raw = _ast_literal(kw.get("nargs"))
        const_raw = _ast_literal(kw.get("const"))
        choices_raw = kw.get("choices")

        choices_str = None
        if choices_raw is not None and isinstance(choices_raw, (ast.List, ast.Tuple)):
            choices_str = ", ".join(
                str(_ast_literal(e)) for e in choices_raw.elts
            )

        actions.append(
            {
                "option_strings": option_strings,
                "type": type_str,
                "default": default_raw,
                "action": action_raw,
                "help": help_raw,
                "nargs": nargs_raw,
                "const": const_raw,
                "choices": choices_str,
            }
        )

    return actions


# ---------------------------------------------------------------------------
# Markdown generation
# ---------------------------------------------------------------------------


def _escape_md(text):
    """Escape pipe characters for Markdown tables."""
    if text is None:
        return ""
    return str(text).replace("|", "\\|")


def _format_help_text(raw_help):
    """Normalise the raw help string for display."""
    if raw_help is None:
        return ""
    # Collapse multi-line strings (some tools use triple-quoted help)
    text = " ".join(raw_help.split())
    return _escape_md(text)


def _is_positional(action):
    """Return True if the action is a positional argument (no ``-`` prefix)."""
    return bool(action["option_strings"]) and not any(
        s.startswith("-") for s in action["option_strings"]
    )


def _format_flag(action):
    """Format the flag column for one action."""
    strs = action["option_strings"]
    if not strs:
        return "(unknown)"

    # Positional
    if _is_positional(action):
        return f"``{strs[0]}``"

    # Optional – show short flag first if present
    short = [s for s in strs if s.startswith("-") and not s.startswith("--")]
    long_ = [s for s in strs if s.startswith("--")]

    parts = short + long_
    return ", ".join(f"``{p}``" for p in parts)


def _format_type(action):
    """Format the type column."""
    act = action.get("action")
    if act in ("store_true", "store_false"):
        return "flag"

    t = action.get("type")
    if t:
        return f"``{t}``"

    nargs = action.get("nargs")
    if nargs and "REMAINDER" in str(nargs):
        return "list"

    return "``str``"


def _format_default(action):
    """Format the default column."""
    act = action.get("action")
    if act in ("store_true",):
        return "``False``"
    if act in ("store_false",):
        return "``True``"

    d = action.get("default")
    if d is None:
        return "-"
    if d == "None":
        return "-"
    return f"``{_escape_md(d)}``"


def _actions_to_table(actions):
    """Build a Markdown table from a list of action dicts."""
    positionals = [a for a in actions if _is_positional(a)]
    optionals = [a for a in actions if not _is_positional(a)]

    lines = []
    lines.append("| Flag | Type | Default | Description |")
    lines.append("|------|------|---------|-------------|")

    for action in positionals + optionals:
        flag = _format_flag(action)
        type_ = _format_type(action)
        default = _format_default(action)
        help_ = _format_help_text(action.get("help"))

        extra = []
        if action.get("choices"):
            extra.append(f"choices: {action['choices']}")
        if action.get("nargs") and "REMAINDER" not in str(action["nargs"]):
            extra.append(f"nargs={action['nargs']}")
        if action.get("const") and action["const"] != "None":
            extra.append(f"const=``{action['const']}``")
        if extra:
            help_ = (help_ + " " if help_ else "") + "(" + "; ".join(extra) + ")"

        lines.append(f"| {flag} | {type_} | {default} | {help_} |")

    return "\n".join(lines)


def _build_tool_section(spec, actions):
    """Build the full Markdown section for one tool."""
    lines = []
    lines.append(f"## {spec['title']}")
    lines.append("")
    lines.append(spec["description"])
    lines.append("")

    has_remainder = any(
        a.get("nargs") and "REMAINDER" in str(a["nargs"]) for a in actions
    )

    lines.append(_actions_to_table(actions))
    lines.append("")

    if has_remainder:
        lines.append(
            "> **Tip:** trailing ``opts`` arguments allow overriding any experiment "
            "config field, e.g. ``max_epoch=300 data_num_workers=8``."
        )
        lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Full document assembly
# ---------------------------------------------------------------------------


DOC_HEADER = """\
<!--
  AUTO-GENERATED FILE — DO NOT EDIT BY HAND

  Regenerate with:
      python tools/generate_cli_docs.py

  Verify (CI-friendly, no GPU needed):
      python tools/generate_cli_docs.py --check
-->

# CLI Reference

This page documents every command-line argument accepted by the YOLOX tool
scripts.  The tables are **auto-generated** from the ``argparse`` definitions
in each script's ``make_parser()`` function, so they always reflect the
current source code.

All scripts share a common workflow:

1. Specify the experiment config with ``-f <exp_file>`` **or** ``-n <model_name>``.
2. Provide a checkpoint via ``-c <ckpt_path>`` (except for ``train.py`` which
   can train from scratch).
3. Append ``key=value`` pairs at the end to override any experiment config
   field on the fly.

---

"""


def generate_full_doc(root: str) -> str:
    """Generate the complete CLI reference Markdown document."""
    parts = [DOC_HEADER]

    # Table of contents
    parts.append("## Contents\n")
    for i, spec in enumerate(TOOL_SPECS, 1):
        anchor = spec["title"].split("(")[0].strip().lower().replace(" ", "-")
        label = spec["title"].split("(")[0].strip()
        parts.append(f"{i}. [{label}](#{anchor})")
    parts.append("\n---\n")

    for spec in TOOL_SPECS:
        src_path = os.path.join(root, spec["path"])
        with open(src_path, "r", encoding="utf-8") as fh:
            source = fh.read()

        actions = _extract_actions_from_make_parser(source)
        parts.append(_build_tool_section(spec, actions))

    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Check / diff mode
# ---------------------------------------------------------------------------


def _check_up_to_date(root: str, output_path: str) -> bool:
    """Return True if the file at *output_path* matches freshly
    generated content.  Prints a unified diff on mismatch.
    """
    expected = generate_full_doc(root)

    if not os.path.exists(output_path):
        print(f"ERROR: {output_path} does not exist.", file=sys.stderr)
        print("Run:  python tools/generate_cli_docs.py", file=sys.stderr)
        return False

    with open(output_path, "r", encoding="utf-8") as fh:
        actual = fh.read()

    if expected == actual:
        return True

    diff = difflib.unified_diff(
        actual.splitlines(keepends=True),
        expected.splitlines(keepends=True),
        fromfile=f"{output_path} (on disk)",
        tofile=f"{output_path} (expected)",
    )
    print("ERROR: CLI reference doc is out of date!\n", file=sys.stderr)
    sys.stderr.writelines(diff)
    print(
        "\nRun the following to regenerate:\n"
        "    python tools/generate_cli_docs.py\n",
        file=sys.stderr,
    )
    return False


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_cli_parser():
    p = argparse.ArgumentParser(
        description=(
            "Generate CLI argument documentation for YOLOX tool scripts. "
            "Uses AST parsing — no GPU or heavy dependencies required."
        ),
    )
    p.add_argument(
        "--output",
        default="docs/cli_reference.md",
        help="Output Markdown file (default: docs/cli_reference.md)",
    )
    p.add_argument(
        "--root",
        default=None,
        help="Repository root directory (default: auto-detect from script location)",
    )
    p.add_argument(
        "--check",
        action="store_true",
        help=(
            "Check mode: exit 0 if docs are up-to-date, exit 1 otherwise. "
            "Useful for CI pipelines."
        ),
    )
    return p


def main():
    args = build_cli_parser().parse_args()

    # Resolve repo root
    if args.root:
        root = args.root
    else:
        root = str(Path(__file__).resolve().parent.parent)

    output_path = os.path.join(root, args.output) if not os.path.isabs(args.output) else args.output

    # Validate source files exist
    for spec in TOOL_SPECS:
        src = os.path.join(root, spec["path"])
        if not os.path.exists(src):
            print(f"ERROR: {src} not found. Is --root correct?", file=sys.stderr)
            sys.exit(1)

    if args.check:
        ok = _check_up_to_date(root, output_path)
        sys.exit(0 if ok else 1)

    # Generate & write
    doc = generate_full_doc(root)
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as fh:
        fh.write(doc)

    print(f"Generated: {output_path}")
    for spec in TOOL_SPECS:
        print(f"  - {spec['path']}")


if __name__ == "__main__":
    main()
