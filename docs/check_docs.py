#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

"""Lightweight, dependency-free validator for the YOLOX documentation site.

It parses every ``.. toctree::`` directive in ``docs/index.rst`` and checks
that each referenced document actually resolves to a real file *before* Sphinx
is invoked. This is especially useful for the "Deployment" section, whose
entries (``demo/trt_py_readme`` etc.) are symlinks into the repository
``demo/`` tree -- if one of those READMEs is moved or renamed the symlink
dangles and ``sphinx-build`` fails with an opaque error.

On failure the missing targets are listed together with the most likely real
README path so the toctree (or the symlink) can be fixed quickly.

Run it locally or in CI with::

    python docs/check_docs.py

Exit codes: 0 = all targets resolve, 1 = one or more broken targets,
2 = the index file could not be read.
"""

import argparse
import difflib
import os
import re
import sys
from collections import namedtuple
from pathlib import Path

# Source suffixes Sphinx will try, in the same order as ``source_suffix`` in
# ``conf.py``. A toctree entry "foo/bar" may live at "foo/bar.rst" or
# "foo/bar.md".
SUFFIXES = (".rst", ".md")

# Short tokens used in the deployment toctree entries mapped to the words that
# actually appear in the on-disk ``demo/`` paths. Used only to *rank* README
# suggestions; the full list of real READMEs is always printed as ground truth.
ALIASES = {
    "trt": "tensorrt",
    "py": "python",
    "cpp": "cpp",
    "onnx": "onnxruntime",
    "megengine": "megengine",
    "ncnn": "ncnn",
    "openvino": "openvino",
    "android": "android",
}

_TOCTREE_RE = re.compile(r"^(?P<indent>\s*)\.\.\s+toctree::\s*$")
_OPTION_RE = re.compile(r"^\s*:[^:]+:")
_CAPTION_RE = re.compile(r"^\s*:caption:\s*(?P<caption>.+?)\s*$")
_TITLED_TARGET_RE = re.compile(r".*<(?P<target>[^>]+)>\s*$")

# A single toctree entry and where it came from.
Entry = namedtuple("Entry", ["target", "caption", "lineno"])


def parse_toctree(index_path):
    """Return the list of :class:`Entry` referenced by every toctree block."""
    text = index_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    entries = []
    i = 0
    n = len(lines)
    while i < n:
        match = _TOCTREE_RE.match(lines[i])
        if not match:
            i += 1
            continue
        directive_indent = len(match.group("indent"))
        caption = "(no caption)"
        i += 1
        while i < n:
            line = lines[i]
            if not line.strip():
                i += 1
                continue
            indent = len(line) - len(line.lstrip())
            if indent <= directive_indent:
                # Dedent ends the directive body; reprocess this line.
                break
            cap = _CAPTION_RE.match(line)
            if cap:
                caption = cap.group("caption")
                i += 1
                continue
            if _OPTION_RE.match(line):
                i += 1
                continue
            target = _extract_target(line.strip())
            if target is not None:
                entries.append(Entry(target=target, caption=caption, lineno=i + 1))
            i += 1
    return entries


def _extract_target(raw):
    """Pull the document name out of a raw toctree entry line.

    Handles the bare ``foo/bar`` form and the ``Title <foo/bar>`` form, and
    skips external URLs and the ``self`` pseudo-entry.
    """
    titled = _TITLED_TARGET_RE.match(raw)
    if titled:
        raw = titled.group("target").strip()
    if not raw or raw == "self":
        return None
    if raw.startswith(("http://", "https://")):
        return None
    return raw


def resolve_target(docs_dir, target):
    """Check whether ``target`` resolves to a real source file.

    Returns a dict with keys: ``ok`` (bool), ``reason`` (str, only when not
    ok) and ``intended`` (Path | None, the symlink destination when the
    failure is a dangling symlink).
    """
    candidates = [docs_dir / (target + suffix) for suffix in SUFFIXES]
    # ``exists()`` follows symlinks and returns False for a dangling one,
    # which is exactly the broken state we want to catch.
    for candidate in candidates:
        if candidate.exists():
            return {"ok": True}

    # Nothing resolved. Produce the most informative reason we can.
    dangling = next((c for c in candidates if c.is_symlink()), None)
    if dangling is not None:
        link = os.readlink(dangling)
        intended = (dangling.parent / link).resolve()
        return {
            "ok": False,
            "reason": "symlink {} -> {} (target missing)".format(
                _short(dangling), link
            ),
            "intended": intended,
        }
    looked = ", ".join(_short(c) for c in candidates)
    return {
        "ok": False,
        "reason": "no source file found (looked for: {})".format(looked),
        "intended": None,
    }


def collect_readmes(demo_dir):
    """Return every README* file under ``demo_dir`` (sorted, de-duplicated)."""
    if not demo_dir.is_dir():
        return []
    found = set()
    for pattern in ("README*", "readme*"):
        for path in demo_dir.rglob(pattern):
            if path.is_file():
                found.add(path)
    return sorted(found)


def suggest_readme(target, intended, readmes):
    """Return up to two likely real README paths for a broken ``target``.

    Priority:
      1. If the dangling symlink points into a directory that still exists,
         offer the README(s) actually living there (the rename case).
      2. Otherwise rank all known READMEs by how many of the target's tokens
         (expanded via :data:`ALIASES`) appear in their path.
    """
    if intended is not None:
        intended_dir = intended.parent
        if intended_dir.is_dir():
            local = [p for p in readmes if p.parent == intended_dir]
            if local:
                return [_short(p) for p in local]

    tokens = _target_tokens(target)
    if not tokens:
        return []

    def score(path):
        lowered = _short(path).lower()
        token_hits = sum(1 for tok in tokens if tok in lowered)
        ratio = difflib.SequenceMatcher(None, " ".join(sorted(tokens)), lowered).ratio()
        return (token_hits, ratio)

    ranked = sorted(readmes, key=score, reverse=True)
    best = [p for p in ranked if score(p)[0] > 0][:2]
    return [_short(p) for p in best]


def _target_tokens(target):
    """Tokenize a toctree target into alias-expanded lowercase tokens."""
    base = target.split("/")[-1]
    base = re.sub(r"_?readme$", "", base)
    expanded = set()
    for tok in re.split(r"[_\-/]", base):
        if not tok:
            continue
        tok = tok.lower()
        expanded.add(tok)
        if tok in ALIASES:
            expanded.add(ALIASES[tok])
    return expanded


def _short(path):
    """Render ``path`` relative to the repository root with forward slashes."""
    try:
        rel = os.path.relpath(str(path), str(REPO_ROOT))
    except ValueError:
        rel = str(path)
    return rel.replace(os.sep, "/")


def check(index_path, docs_dir, demo_dir):
    """Validate every toctree target. Returns (problems, total_checked)."""
    entries = parse_toctree(index_path)
    readmes = collect_readmes(demo_dir)
    problems = []
    for entry in entries:
        result = resolve_target(docs_dir, entry.target)
        if result["ok"]:
            continue
        suggestions = suggest_readme(entry.target, result.get("intended"), readmes)
        problems.append((entry, result["reason"], suggestions))
    return problems, len(entries), readmes


def _report(problems, total, readmes, index_path):
    """Print a human-readable validation report."""
    if not problems:
        print(
            "Doc check OK: all {} toctree target(s) in {} resolve.".format(
                total, _short(index_path)
            )
        )
        return

    print(
        "Doc check FAILED: {} of {} toctree target(s) in {} are broken.\n".format(
            len(problems), total, _short(index_path)
        )
    )
    for entry, reason, suggestions in problems:
        print(
            '  - {target}   (section "{caption}", {index}:{lineno})'.format(
                target=entry.target,
                caption=entry.caption,
                index=_short(index_path),
                lineno=entry.lineno,
            )
        )
        print("      reason: {}".format(reason))
        if suggestions:
            print("      suggested README path: {}".format(suggestions[0]))
            for extra in suggestions[1:]:
                print("                          or: {}".format(extra))
        else:
            print("      suggested README path: (no close match found)")
        print("")

    if readmes:
        print("Available demo README files:")
        for path in readmes:
            print("  - {}".format(_short(path)))
    print(
        "\nFix the toctree entry in {idx} (or repoint the docs/demo symlink) "
        "to one of the paths above.".format(idx=_short(index_path))
    )


def main(argv=None):
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Validate that docs/index.rst toctree targets exist."
    )
    parser.add_argument(
        "--index",
        type=Path,
        default=here / "index.rst",
        help="Path to the master rst with the toctree (default: docs/index.rst).",
    )
    parser.add_argument(
        "--demo-dir",
        type=Path,
        default=REPO_ROOT / "demo",
        help="Directory scanned for real README files used in suggestions.",
    )
    args = parser.parse_args(argv)

    index_path = args.index.resolve()
    if not index_path.is_file():
        print("Doc check ERROR: index file not found: {}".format(index_path), file=sys.stderr)
        return 2

    docs_dir = index_path.parent
    problems, total, readmes = check(index_path, docs_dir, args.demo_dir.resolve())
    _report(problems, total, readmes, index_path)
    return 1 if problems else 0


# Repository root is the parent of the docs directory holding this file.
REPO_ROOT = Path(__file__).resolve().parent.parent


if __name__ == "__main__":
    sys.exit(main())
