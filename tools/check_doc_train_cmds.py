#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.
"""Validate (and optionally sync) the default training examples in the docs.

The quick-start docs (``README.md`` and ``docs/quick_run.md``) show training
commands such as ``-f exps/default/<model>.py`` and ``-n yolox-<model>``.  These
are easy to get wrong because of how ``tools/train.py`` actually resolves them:

* A ``-f`` path is imported verbatim by ``yolox.exp.get_exp_by_file``, so it
  must point at a file that exists under ``exps/default``.  Those files use an
  underscore (``yolox_s.py``), not a hyphen.
* A ``-n`` name is passed through ``str.replace("-", "_")`` by
  ``yolox.exp.get_exp_by_name`` before the matching ``exps/default`` module is
  imported, so ``yolox-s`` must resolve to an existing ``yolox_s.py``.

Usage::

    python tools/check_doc_train_cmds.py          # check, exit 1 on mismatch
    python tools/check_doc_train_cmds.py --fix     # auto-correct hyphenated paths

The ``--fix`` mode only performs the one mechanically-safe rewrite: a
hyphenated ``exps/default/yolox-x.py`` becomes the real underscore form when
(and only when) the underscore file exists and the hyphen one does not.
"""
import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOC_FILES = ("README.md", "docs/quick_run.md")
EXP_DIR = "exps/default"

# An ``exps/default/<stem>.py`` reference anywhere inside a fenced code block.
_EXP_PATH_RE = re.compile(r"exps/default/([A-Za-z0-9_.\-]+)\.py")
# An explicit ``-n <name>`` flag.
_NAME_FLAG_RE = re.compile(r"-n\s+(yolox[-_][A-Za-z0-9]+)")
# A continuation line that holds only a model name, e.g. "        yolox-m".
_NAME_LINE_RE = re.compile(r"^(yolox[-_][A-Za-z0-9]+)$")
_FENCE_RE = re.compile(r"^```")


def _valid_exp_stems(repo_root):
    """Return the set of real exp module stems, e.g. {"yolox_s", "yolox_m", ...}."""
    exp_dir = Path(repo_root) / EXP_DIR
    return {p.stem for p in exp_dir.glob("*.py") if p.stem != "__init__"}


def _iter_code_blocks(lines):
    """Yield each fenced ``` code block as a list of ``(lineno, text)`` tuples."""
    block, in_block = [], False
    for i, line in enumerate(lines, 1):
        if _FENCE_RE.match(line):
            if in_block:
                yield block
                block = []
            in_block = not in_block
            continue
        if in_block:
            block.append((i, line))
    # An unterminated trailing block is ignored on purpose.


def check_docs(repo_root=REPO_ROOT):
    """Return a list of human-readable problem strings (empty means all good)."""
    repo_root = Path(repo_root)
    valid = _valid_exp_stems(repo_root)
    problems = []
    for doc in DOC_FILES:
        lines = (repo_root / doc).read_text(encoding="utf-8").splitlines()
        for block in _iter_code_blocks(lines):
            is_train = "train" in "\n".join(text for _, text in block)
            for lineno, text in block:
                # 1) Every exps/default/*.py path must exist on disk.
                for match in _EXP_PATH_RE.finditer(text):
                    stem = match.group(1)
                    if (repo_root / EXP_DIR / f"{stem}.py").is_file():
                        continue
                    fixed = stem.replace("-", "_")
                    hint = f" (did you mean {EXP_DIR}/{fixed}.py?)" if fixed in valid else ""
                    problems.append(
                        f"{doc}:{lineno}: {EXP_DIR}/{stem}.py does not exist{hint}"
                    )
                # 2) -n names (and continuation names) must resolve to a real exp.
                if not is_train:
                    continue
                names = _NAME_FLAG_RE.findall(text)
                line_name = _NAME_LINE_RE.match(text.strip())
                if line_name:
                    names.append(line_name.group(1))
                for name in names:
                    target = name.replace("-", "_")
                    if target not in valid:
                        problems.append(
                            f"{doc}:{lineno}: -n {name} has no matching "
                            f"{EXP_DIR}/{target}.py"
                        )
    return problems


def fix_docs(repo_root=REPO_ROOT):
    """Rewrite hyphenated ``exps/default/yolox-x.py`` paths to the underscore form.

    Only a path whose underscore variant exists (and whose hyphen variant does
    not) is rewritten.  Returns a list of ``(doc, lineno, before, after)`` tuples
    describing every change made.
    """
    repo_root = Path(repo_root)
    valid = _valid_exp_stems(repo_root)
    changes = []
    for doc in DOC_FILES:
        path = repo_root / doc
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        modified = False
        for idx, line in enumerate(lines):

            def _repl(match, _lineno=idx + 1):
                stem = match.group(1)
                if (repo_root / EXP_DIR / f"{stem}.py").is_file():
                    return match.group(0)
                fixed = stem.replace("-", "_")
                if fixed not in valid:
                    return match.group(0)
                changes.append((doc, _lineno, stem, fixed))
                return f"{EXP_DIR}/{fixed}.py"

            new_line = _EXP_PATH_RE.sub(_repl, line)
            if new_line != line:
                lines[idx] = new_line
                modified = True
        if modified:
            path.write_text("".join(lines), encoding="utf-8")
    return changes


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check that the docs' default training examples match "
                    "tools/train.py and exps/default."
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="auto-correct hyphenated exps/default/*.py paths in the docs",
    )
    args = parser.parse_args(argv)

    if args.fix:
        changes = fix_docs()
        for doc, lineno, before, after in changes:
            print(f"fixed {doc}:{lineno}: {EXP_DIR}/{before}.py -> {EXP_DIR}/{after}.py")
        if not changes:
            print("Nothing to fix: doc training examples already use real exp paths.")
        # Re-check so --fix still surfaces anything it could not auto-correct.
        remaining = check_docs()
        for problem in remaining:
            print(f"WARNING: {problem}")
        return 1 if remaining else 0

    problems = check_docs()
    if not problems:
        print("OK: doc training examples are consistent with tools/train.py and "
              f"{EXP_DIR}.")
        return 0
    print("Found inconsistent training examples in the docs:")
    for problem in problems:
        print(f"  {problem}")
    print("\nRun `python tools/check_doc_train_cmds.py --fix` to auto-correct "
          "hyphenated exps/default paths.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
