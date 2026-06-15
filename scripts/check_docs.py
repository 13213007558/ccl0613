#!/usr/bin/env python3
"""
Validate toctree targets in docs/index.rst.

Checks:
  1. Every toctree target in index.rst resolves to an existing file.
  2. Symlinks under docs/ point to valid targets.
  3. No orphan documents exist (files in docs/ not referenced by any toctree).

Usage:
    python scripts/check_docs.py            # from repo root
    python scripts/check_docs.py --strict   # also fail on orphan documents

Exit codes:
    0  All checks passed
    1  One or more checks failed
"""

import os
import re
import sys
import argparse
from pathlib import Path
from difflib import get_close_matches


REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
INDEX_RST = DOCS_DIR / "index.rst"
SOURCE_SUFFIXES = [".rst", ".md"]


def parse_toctree_targets(index_rst: Path) -> list[tuple[str, int]]:
    """Extract toctree targets from an .rst file.

    Returns a list of (target, line_number) tuples.
    """
    targets = []
    in_toctree = False
    options_done = False

    with open(index_rst, encoding="utf-8") as f:
        for lineno, raw_line in enumerate(f, start=1):
            line = raw_line.rstrip()

            # Detect start of a toctree directive
            if re.match(r"^\.\.\s+toctree::", line):
                in_toctree = True
                options_done = False
                continue

            if in_toctree:
                # Blank line separates options from content
                if line.strip() == "":
                    if not options_done:
                        options_done = True
                    continue

                # Option lines start with ':'
                if line.strip().startswith(":"):
                    options_done = False
                    continue

                # Indented lines after options are targets
                if options_done and line.startswith("   ") and line.strip():
                    target = line.strip()
                    # Skip hidden entries (starting with _)
                    if not target.startswith("_"):
                        targets.append((target, lineno))
                    continue

                # Non-indented, non-blank line ends the toctree block
                if not line.startswith(" ") and line.strip():
                    in_toctree = False

    return targets


def resolve_target(target: str) -> tuple[Path | None, bool]:
    """Try to resolve a toctree target to an existing file.

    Returns (path, is_broken_symlink). A broken symlink still returns the path
    so the caller can inspect it, but is_broken_symlink will be True.
    """
    for suffix in SOURCE_SUFFIXES:
        candidate = DOCS_DIR / (target + suffix)
        if candidate.is_symlink():
            # lexists=True even for broken symlinks; exists()=False if target missing
            return candidate, not candidate.exists()
        if candidate.exists():
            return candidate, False
    # Also check if the target itself is a file with no extension added
    candidate = DOCS_DIR / target
    if candidate.is_symlink():
        return candidate, not candidate.exists()
    if candidate.is_file():
        return candidate, False
    return None, False


def find_all_docs_files() -> set[str]:
    """Find all source files under docs/, returning relative paths without extension."""
    found = set()
    for root, _dirs, files in os.walk(DOCS_DIR):
        for fname in files:
            fpath = Path(root) / fname
            if fpath.suffix in SOURCE_SUFFIXES:
                rel = fpath.relative_to(DOCS_DIR)
                # Use posix path and strip extension
                stem = str(rel.with_suffix(""))
                found.add(stem)
    return found


def find_readme_files() -> list[str]:
    """Find all README.md files in the repo, returning relative paths."""
    readmes = []
    for root, _dirs, files in os.walk(REPO_ROOT):
        # Skip hidden dirs, _build, node_modules, etc.
        rel_root = Path(root).relative_to(REPO_ROOT)
        parts = rel_root.parts
        if any(p.startswith(".") or p in ("_build", "node_modules", "__pycache__") for p in parts):
            continue
        for fname in files:
            if fname == "README.md":
                rel = str(Path(root, fname).relative_to(REPO_ROOT))
                readmes.append(rel)
    return sorted(readmes)


def suggest_paths(missing_target: str, all_readmes: list[str]) -> list[str]:
    """Suggest actual README paths that might match the missing target."""
    # Extract keywords from the target name
    target_lower = missing_target.lower().replace("_", " ").replace("-", " ")
    keywords = set(target_lower.split())
    # Remove very short or generic words
    keywords -= {"demo", "readme", "py", "cpp", "md"}

    scored = []
    for readme in all_readmes:
        readme_lower = readme.lower().replace("/", " ").replace("_", " ").replace("-", " ")
        readme_words = set(readme_lower.split())
        overlap = keywords & readme_words
        if overlap:
            scored.append((len(overlap), readme))

    scored.sort(key=lambda x: (-x[0], x[1]))
    suggestions = [s[1] for s in scored[:3]]

    # Also try fuzzy matching on the filename portion
    if not suggestions:
        target_name = Path(missing_target).name
        matches = get_close_matches(target_name, [Path(r).stem.lower() for r in all_readmes], n=3, cutoff=0.4)
        for m in matches:
            for r in all_readmes:
                if Path(r).stem.lower() == m and r not in suggestions:
                    suggestions.append(r)

    return suggestions


def main():
    parser = argparse.ArgumentParser(description="Validate docs/index.rst toctree targets.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Also fail on orphan documents not referenced by any toctree.",
    )
    parser.add_argument(
        "--docs-dir",
        type=str,
        default=None,
        help="Override docs directory (default: <repo>/docs).",
    )
    args = parser.parse_args()

    global DOCS_DIR, INDEX_RST
    if args.docs_dir:
        DOCS_DIR = Path(args.docs_dir).resolve()
        INDEX_RST = DOCS_DIR / "index.rst"

    errors = []
    warnings = []

    # ----------------------------------------------------------------
    # 1. Parse toctree targets
    # ----------------------------------------------------------------
    if not INDEX_RST.exists():
        print(f"ERROR: {INDEX_RST} does not exist.", file=sys.stderr)
        sys.exit(1)

    targets = parse_toctree_targets(INDEX_RST)
    if not targets:
        print("WARNING: No toctree targets found in index.rst. Is the file well-formed?", file=sys.stderr)

    print(f"Found {len(targets)} toctree target(s) in {INDEX_RST.relative_to(REPO_ROOT)}\n")

    # ----------------------------------------------------------------
    # 2. Check each target exists and symlinks are valid
    # ----------------------------------------------------------------
    all_readmes = find_readme_files()
    referenced = set()

    for target, lineno in targets:
        referenced.add(target)
        resolved, broken = resolve_target(target)

        if resolved is None:
            suggestions = suggest_paths(target, all_readmes)
            msg = f"  MISSING  {target}  (line {lineno})"
            if suggestions:
                msg += "\n" + "\n".join(f"           Did you mean: {s}?" for s in suggestions)
            errors.append(msg)
            continue

        if broken:
            link_target = os.readlink(resolved)
            errors.append(
                f"  BROKEN   {target}  (line {lineno}): "
                f"broken symlink -> {link_target} (target does not exist)"
            )
            continue

        # Show OK status with symlink info
        rel = resolved.relative_to(REPO_ROOT) if str(resolved).startswith(str(REPO_ROOT)) else resolved
        extra = ""
        if resolved.is_symlink():
            link_target = os.readlink(resolved)
            extra = f" -> {link_target}"
        print(f"  OK       {target}  ({rel}{extra})")

    # ----------------------------------------------------------------
    # 3. Detect orphan documents
    # ----------------------------------------------------------------
    all_docs = find_all_docs_files()
    # 'index' is the master doc, not an orphan
    orphans = sorted(all_docs - referenced - {"index"})

    if orphans:
        msg = "Orphan document(s) not in any toctree:"
        for o in orphans:
            msg += f"\n    {o}"
        if args.strict:
            errors.append(msg)
        else:
            warnings.append(msg)

    # ----------------------------------------------------------------
    # 4. Report
    # ----------------------------------------------------------------
    print()

    if warnings:
        print("=" * 60)
        print("WARNINGS")
        print("=" * 60)
        for w in warnings:
            print(w)
        print()

    if errors:
        print("=" * 60)
        print("ERRORS")
        print("=" * 60)
        for e in errors:
            print(e)
        print()
        print(f"FAILED: {len(errors)} error(s) found.")
        sys.exit(1)
    else:
        print("All toctree targets are valid.")
        sys.exit(0)


if __name__ == "__main__":
    main()
