#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

"""Generate and validate the Torch Hub usage section for YOLOX.

This tool reads ``hubconf.py`` to discover the published Torch Hub entrypoints
and their declared dependencies, resolves each entrypoint signature from the
``yolox/models`` package source, and renders a Markdown block that documents how
to load every model with ``torch.hub.load`` (including a ``yolox_custom``
example).

The generated block is written between marker comments in a target Markdown file
(``docs/hub.md`` by default). Run with ``--check`` to verify that the target is
in sync with ``hubconf.py`` without modifying anything.

The tool relies only on the standard library and parses sources with ``ast``; it
never imports ``torch`` and never calls an entrypoint, so it can never trigger a
checkpoint download.
"""
import argparse
import ast
import os
import sys

HUB_REPO = "Megvii-BaseDetection/YOLOX"
BEGIN_MARKER = "<!-- BEGIN AUTO-GENERATED HUB ENTRYPOINTS -->"
END_MARKER = "<!-- END AUTO-GENERATED HUB ENTRYPOINTS -->"

DOC_HEADER = """# Loading YOLOX from Torch Hub

YOLOX provides a [`hubconf.py`](../hubconf.py) entry, so every released model can
be loaded with a single `torch.hub.load` call without cloning this repository.

> The dependencies, entrypoint table and examples below are generated from
> `hubconf.py` by `tools/gen_hub_doc.py`. After changing the hub entrypoints, run
> `python tools/gen_hub_doc.py` to refresh this page, and
> `python tools/gen_hub_doc.py --check` to verify it is in sync.
"""


def repo_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _expr(node):
    """Render a small subset of annotation/default AST nodes to source text."""
    if isinstance(node, ast.Constant):
        return repr(node.value) if isinstance(node.value, str) else str(node.value)
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return "{}.{}".format(_expr(node.value), node.attr)
    if isinstance(node, ast.Subscript):
        return "{}[{}]".format(_expr(node.value), _expr(node.slice))
    if isinstance(node, ast.Index):  # py3.8 wraps the subscript value in Index
        return _expr(node.value)
    if isinstance(node, ast.Tuple):
        return ", ".join(_expr(elt) for elt in node.elts)
    return type(node).__name__


def _format_signature(func):
    """Render a flat call signature for an ``ast.FunctionDef``."""
    positional = func.args.args
    defaults = func.args.defaults
    offset = len(positional) - len(defaults)
    params = []
    for index, arg in enumerate(positional):
        text = arg.arg
        if arg.annotation is not None:
            text += ": " + _expr(arg.annotation)
        if index >= offset:
            text += " = " + _expr(defaults[index - offset])
        params.append(text)
    signature = "{}({})".format(func.name, ", ".join(params))
    if func.returns is not None:
        signature += " -> " + _expr(func.returns)
    return signature


def parse_hubconf(path):
    """Return (dependencies, source_module, entrypoints) declared in hubconf.py."""
    tree = ast.parse(_read(path), filename=path)
    dependencies = []
    module = None
    entrypoints = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if "dependencies" in targets and isinstance(node.value, (ast.List, ast.Tuple)):
                dependencies = [
                    elt.value for elt in node.value.elts
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                ]
        elif isinstance(node, ast.ImportFrom):
            module = node.module
            entrypoints = [alias.name for alias in node.names]
    return dependencies, module, entrypoints


def collect_signatures(models_dir, names):
    """Map each name to its rendered signature, scanning ``models_dir`` sources."""
    wanted = set(names)
    signatures = {}
    for fname in sorted(os.listdir(models_dir)):
        if not fname.endswith(".py"):
            continue
        tree = ast.parse(_read(os.path.join(models_dir, fname)))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in wanted:
                signatures.setdefault(node.name, _format_signature(node))
    return signatures


def render_block(dependencies, module, entrypoints, signatures):
    """Render the auto-generated Markdown block (without the marker comments)."""
    deps = ", ".join("`{}`".format(d) for d in dependencies) or "none"
    lines = [
        "**Dependencies:** {}".format(deps),
        "",
        "Entrypoints published in `hubconf.py` (imported from `{}`):".format(module),
        "",
        "| Entrypoint | Signature |",
        "| --- | --- |",
    ]
    for name in entrypoints:
        signature = signatures.get(name, name + "(...)")
        lines.append("| `{}` | `{}` |".format(name, signature))
    lines.append("")

    sample = "yolox_s" if "yolox_s" in entrypoints else \
        next((name for name in entrypoints if name != "yolox_custom"), None)
    if sample is not None:
        lines += [
            "Load a released model (weights are downloaded on the first call):",
            "",
            "```python",
            "import torch",
            "",
            "# downloads the released checkpoint on first use",
            'model = torch.hub.load("{}", "{}")'.format(HUB_REPO, sample),
            "",
            "# build the architecture only, without downloading any checkpoint",
            'model = torch.hub.load("{}", "{}", pretrained=False)'.format(HUB_REPO, sample),
            "```",
            "",
        ]

    if "yolox_custom" in entrypoints:
        lines += [
            "Load your own model trained from a custom `Exp` file:",
            "",
            "```python",
            "import torch",
            "",
            "model = torch.hub.load(",
            '    "{}", "yolox_custom",'.format(HUB_REPO),
            '    exp_path="your_exp.py", ckpt_path="your_ckpt.pth",',
            ")",
            "```",
            "",
        ]
    return "\n".join(lines).rstrip() + "\n"


def build_region(block):
    return "{}\n\n{}\n\n{}".format(BEGIN_MARKER, block.rstrip(), END_MARKER)


def current_region(content):
    if BEGIN_MARKER not in content or END_MARKER not in content:
        return None
    start = content.index(BEGIN_MARKER)
    end = content.index(END_MARKER) + len(END_MARKER)
    return content[start:end]


def inject(target, region):
    if os.path.exists(target):
        content = _read(target)
        if current_region(content) is not None:
            start = content.index(BEGIN_MARKER)
            end = content.index(END_MARKER) + len(END_MARKER)
            new = content[:start] + region + content[end:]
        else:
            new = content.rstrip() + "\n\n" + region + "\n"
    else:
        new = DOC_HEADER + "\n" + region + "\n"
    with open(target, "w", encoding="utf-8") as f:
        f.write(new)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Generate or validate the YOLOX Torch Hub documentation."
    )
    parser.add_argument(
        "--check", action="store_true",
        help="validate that the target is in sync with hubconf.py without writing",
    )
    parser.add_argument(
        "--target", default=None,
        help="markdown file to update (default: docs/hub.md)",
    )
    parser.add_argument(
        "--print", dest="to_stdout", action="store_true",
        help="print the generated block to stdout and exit",
    )
    args = parser.parse_args(argv)

    root = repo_root()
    hubconf = os.path.join(root, "hubconf.py")
    models_dir = os.path.join(root, "yolox", "models")
    target = args.target or os.path.join(root, "docs", "hub.md")

    dependencies, module, entrypoints = parse_hubconf(hubconf)
    signatures = collect_signatures(models_dir, entrypoints)
    missing = [name for name in entrypoints if name not in signatures]
    if missing:
        print(
            "ERROR: no implementation found for hub entrypoints: {}".format(", ".join(missing)),
            file=sys.stderr,
        )
        return 1

    block = render_block(dependencies, module, entrypoints, signatures)
    if args.to_stdout:
        sys.stdout.write(block)
        return 0

    region = build_region(block)
    if args.check:
        if not os.path.exists(target):
            print(
                "ERROR: {} is missing; run `python tools/gen_hub_doc.py`".format(target),
                file=sys.stderr,
            )
            return 1
        if current_region(_read(target)) != region:
            print(
                "ERROR: {} is out of date; run `python tools/gen_hub_doc.py`".format(target),
                file=sys.stderr,
            )
            return 1
        print("{} is up to date.".format(target))
        return 0

    inject(target, region)
    print("Updated {}".format(target))
    return 0


if __name__ == "__main__":
    sys.exit(main())
