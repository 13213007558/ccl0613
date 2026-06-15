#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate that training/eval/demo examples in docs reference real experiment files.

Scans README.md and docs/quick_run.md for shell code blocks, extracts
``-n <name>`` and ``-f <path>`` arguments, and verifies that the referenced
experiment files actually exist under ``exps/default/``.

Usage::

    python scripts/check_doc.py
"""

import os
import re
import sys
from pathlib import Path

DOCS = ["README.md", "docs/quick_run.md"]
EXP_DIR = "exps/default"

# python tools/train.py  or  python -m yolox.tools.train
CMD_RE = re.compile(r"^\s*python(?:\s+-m\s+yolox\.tools\.\w+|\s+tools/\w+\.py)")
NAME_RE = re.compile(r"(?:^|\s)-n\s+(\S+)")
FILE_RE = re.compile(r"(?:^|\s)-f\s+(\S+)")


def find_repo_root(script_path: str) -> Path:
    return Path(script_path).resolve().parent.parent


def parse_shell_blocks(text: str):
    """Yield lists of (line_number, line_text) for each ```shell``` block."""
    blocks = []
    current = None
    for i, line in enumerate(text.splitlines(), start=1):
        if line.strip().startswith("```"):
            if current is None:
                current = [] if line.strip()[3:].strip() in ("shell", "bash") else None
            else:
                if current:
                    blocks.append(current)
                current = None
        elif current is not None:
            current.append((i, line))
    return blocks


def extract_references(block):
    """Return (names, files) extracted from a shell code block.

    Each item is ``(line_number, value_string)``.
    """
    names, files = [], []
    pending = None  # previous command line awaiting continuations

    for lineno, raw in block:
        line = raw.rstrip()
        if not line.strip():
            pending = None
            continue

        if CMD_RE.match(line):
            pending = (lineno, line)
            m_n = NAME_RE.search(line)
            if m_n:
                names.append((lineno, m_n.group(1)))
            m_f = FILE_RE.search(line)
            if m_f:
                files.append((lineno, m_f.group(1)))
        elif pending is not None:
            # Continuation line — inherits -n/-f context from previous command
            m_n = NAME_RE.search(line)
            m_f = FILE_RE.search(line)
            if m_f and not m_n:
                files.append((lineno, m_f.group(1)))
            elif m_n and not m_f:
                names.append((lineno, m_n.group(1)))

    return names, files


def validate(doc_path: Path, repo_root: Path):
    """Return list of ``(lineno, message)`` error tuples."""
    errors = []
    text = doc_path.read_text(encoding="utf-8")
    exp_dir = repo_root / EXP_DIR
    rel = doc_path.relative_to(repo_root)

    for block in parse_shell_blocks(text):
        names, files = extract_references(block)

        for lineno, name in names:
            fname = name.replace("-", "_") + ".py"
            if not (exp_dir / fname).is_file():
                errors.append((
                    lineno,
                    f"-n '{name}' → {EXP_DIR}/{fname} not found",
                ))

        for lineno, fpath in files:
            if not (repo_root / fpath).is_file():
                fixed = fpath.replace("-", "_")
                hint = f" (did you mean '{fixed}'?)" if fixed != fpath else ""
                errors.append((
                    lineno,
                    f"-f '{fpath}' not found{hint}",
                ))

    return errors


def main():
    repo_root = find_repo_root(__file__)
    total_errors = 0

    for doc in DOCS:
        doc_path = repo_root / doc
        if not doc_path.is_file():
            print(f"WARN: {doc} not found, skipping")
            continue

        errors = validate(doc_path, repo_root)
        for lineno, msg in errors:
            print(f"ERROR: {doc}:{lineno}: {msg}")
        total_errors += len(errors)

    if total_errors == 0:
        print(f"OK: all doc examples in {', '.join(DOCS)} reference valid files")
    else:
        print(f"\nFAILED: {total_errors} error(s) found")
        sys.exit(1)


if __name__ == "__main__":
    main()
