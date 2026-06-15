#!/usr/bin/env python3
# Copyright (c) Megvii, Inc. and its affiliates.
"""
Generate or validate the ``wandb-`` CLI parameter documentation.

Usage
-----
Generate a markdown snippet from the current code::

    python tools/check_wandb_params.py --format markdown

Generate a plain-text table::

    python tools/check_wandb_params.py

Validate that a doc file is in sync (exit 1 on mismatch)::

    python tools/check_wandb_params.py --check docs/quick_run.md

The script introspects ``WandbLogger.__init__`` so the output is always
authoritative with respect to the actual code.
"""

import argparse
import sys
import re


def _get_params():
    """Import and return the authoritative param info dict."""
    from yolox.utils.logger import WandbLogger
    return WandbLogger.get_wandb_params_info()


def format_table():
    """Return a plain-text table of all recognised wandb CLI parameters."""
    params = _get_params()
    rows = []
    for cli_key, info in sorted(params.items()):
        rows.append((cli_key, str(info["default"]), info["type"]))

    if not rows:
        return "(no parameters found)"

    header = ("CLI key", "Default", "Type")
    widths = [max(len(r[i]) for r in [header] + rows) for i in range(3)]
    fmt = "{:<{w0}}  {:<{w1}}  {:<{w2}}"
    lines = [
        fmt.format(*header, w0=widths[0], w1=widths[1], w2=widths[2]),
        fmt.format("-" * widths[0], "-" * widths[1], "-" * widths[2],
                   w0=widths[0], w1=widths[1], w2=widths[2]),
    ]
    for row in rows:
        lines.append(fmt.format(*row, w0=widths[0], w1=widths[1], w2=widths[2]))
    return "\n".join(lines)


def format_markdown():
    """Return a markdown shell snippet listing all recognised parameters."""
    params = _get_params()
    lines = ["```shell", "python tools/train.py .... --logger wandb \\"]
    sorted_keys = sorted(params.keys())
    for i, cli_key in enumerate(sorted_keys):
        default = params[cli_key]["default"]
        placeholder = f"<{cli_key.replace('wandb-', '')}>"
        suffix = " \\" if i < len(sorted_keys) - 1 else ""
        lines.append(f"                {cli_key} {placeholder}{suffix}")
    lines.append("```")
    return "\n".join(lines)


def check_doc(filepath):
    """Check that *filepath* mentions all recognised ``wandb-`` keys.

    Returns (ok: bool, missing: list[str]).
    """
    params = _get_params()
    try:
        with open(filepath, "r") as f:
            content = f.read()
    except FileNotFoundError:
        print(f"ERROR: file not found: {filepath}", file=sys.stderr)
        sys.exit(2)

    missing = [k for k in sorted(params) if k not in content]
    return len(missing) == 0, missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--format", choices=["table", "markdown"], default="table",
        help="Output format (default: table).",
    )
    parser.add_argument(
        "--check", metavar="FILE",
        help="Validate that FILE mentions all recognised wandb- keys. "
             "Exits with code 1 if any key is missing.",
    )
    args = parser.parse_args()

    if args.check:
        ok, missing = check_doc(args.check)
        if ok:
            print(f"OK: {args.check} is in sync with WandbLogger.__init__.")
            sys.exit(0)
        else:
            print(
                f"OUT OF SYNC: {args.check} is missing the following "
                f"wandb- parameters:",
                file=sys.stderr,
            )
            for k in missing:
                print(f"  - {k}", file=sys.stderr)
            print(
                "\nRun `python tools/check_wandb_params.py --format markdown` "
                "to generate the up-to-date snippet.",
                file=sys.stderr,
            )
            sys.exit(1)

    if args.format == "markdown":
        print(format_markdown())
    else:
        print(format_table())


if __name__ == "__main__":
    main()
