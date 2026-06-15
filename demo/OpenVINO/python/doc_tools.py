#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tools for generating and validating OpenVINO Python demo README parameter docs.

This module uses Python's AST module to extract argparse definitions from
``openvino_inference.py`` without importing it, so OpenVINO does not need to
be installed.

Usage::

    # Generate a Markdown parameter table for the README
    python doc_tools.py generate

    # Validate that the README documents every argument
    python doc_tools.py check

    # Regenerate the README parameter section in-place
    python doc_tools.py update
"""

import argparse
import ast
import os
import re
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_PATH = os.path.join(SCRIPT_DIR, "openvino_inference.py")
README_PATH = os.path.join(SCRIPT_DIR, "README.md")

# Python 3.12+ removed ast.Num / ast.Str / ast.NameConstant in favour of
# ast.Constant.  Define no-op fallbacks so isinstance() checks remain valid.
_AST_NUM = getattr(ast, "Num", type(None))
_AST_STR = getattr(ast, "Str", type(None))
_AST_NAMECONST = getattr(ast, "NameConstant", type(None))
_AST_LITERAL_TYPES = (ast.Constant, _AST_NUM, _AST_STR, _AST_NAMECONST)

# Markers used to delimit the auto-generated parameter table in the README.
_BEGIN_MARKER = "<!-- BEGIN_PARAM_TABLE -->"
_END_MARKER = "<!-- END_PARAM_TABLE -->"


# ---------------------------------------------------------------------------
# AST helpers
# ---------------------------------------------------------------------------

def _ast_literal(node):
    """Convert an AST constant / literal node to a Python value."""
    if isinstance(node, ast.Constant):  # Python 3.8+ (and 3.12+ only)
        return node.value
    if isinstance(node, _AST_NUM):
        return node.n
    if isinstance(node, _AST_STR):
        return node.s
    if isinstance(node, _AST_NAMECONST):
        return node.value
    return None


def _is_none(node):
    """Return True if *node* represents ``None``."""
    if isinstance(node, ast.Constant) and node.value is None:
        return True
    if isinstance(node, _AST_NAMECONST) and node.value is None:
        return True
    return False


def _format_default(value):
    """Format a default value for display in a Markdown table."""
    if value is None:
        return "None"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, str):
        return f"`{value}`" if value else "(empty)"
    return str(value)


# ---------------------------------------------------------------------------
# Argument extraction
# ---------------------------------------------------------------------------

def extract_args(script_path: str) -> list:
    """Parse *script_path* with AST and return a list of argparse arguments.

    Each element is a dict with keys:

    * ``flags`` – list of CLI flags, e.g. ``["-m", "--model"]``
    * ``dest``  – destination variable name (derived from flags)
    * ``required`` – bool
    * ``default`` – Python default value (or ``None``)
    * ``help``  – help text string
    * ``type``  – type name string (``"str"``, ``"float"``, etc.)
    * ``is_help`` – bool, True for ``action='help'`` arguments
    """
    with open(script_path) as f:
        tree = ast.parse(f.read(), filename=script_path)

    args = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == "add_argument"):
            continue

        # Positional flag strings
        flags = [_ast_literal(a) for a in node.args if isinstance(a, _AST_LITERAL_TYPES)]
        flags = [f for f in flags if isinstance(f, str)]

        # Keyword arguments -> dict
        kw = {}
        for k in node.keywords:
            if isinstance(k.value, _AST_LITERAL_TYPES):
                kw[k.arg] = _ast_literal(k.value)
            elif isinstance(k.value, ast.Name):
                kw[k.arg] = k.value.id  # e.g. type=str -> "str"
            elif isinstance(k.value, ast.Attribute):
                kw[k.arg] = k.value.attr

        # Skip pure help actions
        is_help = kw.get("action") == "help"

        # Derive dest from flags
        dest = kw.get("dest")
        if not dest:
            for f in flags:
                if f.startswith("--"):
                    dest = f[2:].replace("-", "_")
                    break
            if not dest:
                for f in flags:
                    if f.startswith("-") and not f.startswith("--"):
                        dest = f[1:].replace("-", "_")
                        break

        args.append({
            "flags": flags,
            "dest": dest,
            "required": kw.get("required", False),
            "default": kw.get("default"),
            "help": kw.get("help", ""),
            "type": kw.get("type", "str"),
            "is_help": is_help,
        })

    return args


# ---------------------------------------------------------------------------
# Markdown generation
# ---------------------------------------------------------------------------

def generate_param_table(args: list) -> str:
    """Return a Markdown table describing all *args*."""
    lines = [
        "| Argument | Required | Default | Description |",
        "|:---------|:--------:|:-------:|:------------|",
    ]
    for arg in args:
        if arg["is_help"]:
            flag_str = ", ".join(f"`{f}`" for f in arg["flags"])
            lines.append(f"| {flag_str} | - | - | {arg['help']} |")
            continue

        flag_str = ", ".join(f"`{f}`" for f in arg["flags"])
        required = "Yes" if arg["required"] else "No"
        default = _format_default(arg["default"]) if not arg["required"] else "-"
        help_text = arg["help"].replace("\n", " ").strip()
        lines.append(f"| {flag_str} | {required} | {default} | {help_text} |")

    return "\n".join(lines)


def generate_readme_section(args: list) -> str:
    """Return the full auto-generated README section (with markers)."""
    table = generate_param_table(args)
    return f"{_BEGIN_MARKER}\n{table}\n{_END_MARKER}"


# ---------------------------------------------------------------------------
# README validation
# ---------------------------------------------------------------------------

def check_readme(readme_path: str, args: list) -> list:
    """Return a list of error strings for any arguments missing from *readme_path*."""
    with open(readme_path) as f:
        content = f.read()

    errors = []
    for arg in args:
        if arg["is_help"]:
            continue
        found = any(flag in content for flag in arg["flags"])
        if not found:
            errors.append(
                f"Argument {arg['flags']} (dest={arg['dest']}) "
                f"is defined in openvino_inference.py but missing from README.md"
            )
    return errors


# ---------------------------------------------------------------------------
# README in-place update
# ---------------------------------------------------------------------------

def update_readme(readme_path: str, args: list) -> str:
    """Replace (or insert) the parameter table section in the README.

    Returns the updated content and writes it to *readme_path*.
    """
    with open(readme_path) as f:
        content = f.read()

    section = generate_readme_section(args)

    pattern = re.compile(
        re.escape(_BEGIN_MARKER) + r".*?" + re.escape(_END_MARKER),
        re.DOTALL,
    )

    if pattern.search(content):
        new_content = pattern.sub(section, content)
    else:
        # Insert after the "## Demo" heading's first code block
        # Fallback: append at end
        new_content = content.rstrip() + "\n\n" + section + "\n"

    with open(readme_path, "w") as f:
        f.write(new_content)

    return new_content


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Generate or validate OpenVINO Python demo README parameter documentation."
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("generate", help="Print a Markdown parameter table to stdout")
    sub.add_parser("check", help="Validate README contains all arguments (exit 1 on failure)")
    sub.add_parser("update", help="Update README parameter table in-place")

    parsed = parser.parse_args()

    if not parsed.command:
        parser.print_help()
        return 1

    args = extract_args(SCRIPT_PATH)

    if parsed.command == "generate":
        print(generate_param_table(args))
        return 0

    if parsed.command == "check":
        errors = check_readme(README_PATH, args)
        if errors:
            print("Documentation validation FAILED:")
            for err in errors:
                print(f"  - {err}")
            return 1
        print("OK: All arguments from openvino_inference.py are documented in README.md")
        return 0

    if parsed.command == "update":
        update_readme(README_PATH, args)
        print(f"Updated parameter table in {README_PATH}")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
