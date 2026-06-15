#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

"""
Validate all Torch Hub entry points for YOLOX without downloading weights.

Directly imports factory functions from yolox.models and calls each with
pretrained=False (or minimal args for yolox_custom) to verify they return
valid YOLOX model instances.

Usage:
    python tools/validate_hub.py
"""

import os
import sys
import tempfile
import traceback

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

# Minimal experiment file content for yolox_custom validation
_MINIMAL_EXP_CONTENT = '''\
import os
from yolox.exp import Exp as MyExp


class Exp(MyExp):
    def __init__(self):
        super(Exp, self).__init__()
        self.depth = 0.33
        self.width = 0.50
        self.num_classes = 10
        self.data_dir = "datasets/coco128"
        self.train_ann = "instances_train2017.json"
        self.val_ann = "instances_val2017.json"
        self.max_epoch = 1
        self.exp_name = os.path.split(os.path.realpath(__file__))[1].split(".")[0]
'''

# Standard models and their call kwargs (pretrained=False to avoid downloads)
_STANDARD_MODELS = [
    "yolox_tiny",
    "yolox_nano",
    "yolox_s",
    "yolox_m",
    "yolox_l",
    "yolox_x",
    "yolov3",
]


def _validate_standard(name, factory):
    """Validate a standard model entry point."""
    model = factory(pretrained=False, device="cpu")
    cls_name = model.__class__.__name__
    assert cls_name == "YOLOX", f"Expected YOLOX, got {cls_name}"
    return cls_name


def _validate_custom():
    """Validate yolox_custom with a temporary experiment file."""
    from yolox.models import yolox_custom

    tmpfile = None
    try:
        fd, tmpfile = tempfile.mkstemp(suffix=".py", prefix="yolox_hub_test_")
        with os.fdopen(fd, "w") as f:
            f.write(_MINIMAL_EXP_CONTENT)

        model = yolox_custom(exp_path=tmpfile, ckpt_path=None, device="cpu")
        cls_name = model.__class__.__name__
        assert cls_name == "YOLOX", f"Expected YOLOX, got {cls_name}"
        return cls_name
    finally:
        if tmpfile and os.path.exists(tmpfile):
            os.unlink(tmpfile)


def _validate_hubconf_structure():
    """Validate hubconf.py structure: dependencies list and all imports present."""
    import ast

    hubconf_path = os.path.join(_REPO_ROOT, "hubconf.py")
    with open(hubconf_path, "r") as f:
        tree = ast.parse(f.read(), filename=hubconf_path)

    deps_found = False
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "dependencies":
                    deps_found = True
                    assert isinstance(node.value, ast.List), \
                        "dependencies should be a list"
                    assert "torch" in [elt.value for elt in node.value.elts
                                       if isinstance(elt, ast.Constant)], \
                        "dependencies must include 'torch'"
        if isinstance(node, ast.ImportFrom) and node.module and "yolox.models" in node.module:
            for alias in node.names:
                imports.append(alias.asname or alias.name)

    assert deps_found, "hubconf.py must define a `dependencies` variable"
    expected = set(_STANDARD_MODELS + ["yolox_custom"])
    actual = set(imports)
    missing = expected - actual
    assert not missing, f"hubconf.py missing entry points: {missing}"
    return len(imports)


def main():
    from torch import nn

    results = []
    all_passed = True

    # 1. Validate hubconf.py structure
    print("=" * 60)
    print("YOLOX Torch Hub Validation (no weight downloads)")
    print("=" * 60)
    print()

    try:
        n = _validate_hubconf_structure()
        results.append(("hubconf.py structure", "PASS", f"{n} entry points"))
    except Exception as e:
        results.append(("hubconf.py structure", "FAIL", str(e)))
        all_passed = False

    # 2. Validate standard models
    from yolox.models import (
        yolox_tiny, yolox_nano, yolox_s, yolox_m,
        yolox_l, yolox_x, yolov3,
    )
    factory_map = {
        "yolox_tiny": yolox_tiny, "yolox_nano": yolox_nano,
        "yolox_s": yolox_s, "yolox_m": yolox_m,
        "yolox_l": yolox_l, "yolox_x": yolox_x,
        "yolov3": yolov3,
    }

    for name in _STANDARD_MODELS:
        try:
            cls = _validate_standard(name, factory_map[name])
            results.append((name, "PASS", cls))
        except Exception:
            results.append((name, "FAIL", traceback.format_exc().strip().split("\n")[-1]))
            all_passed = False

    # 3. Validate yolox_custom
    try:
        cls = _validate_custom()
        results.append(("yolox_custom", "PASS", cls))
    except Exception:
        results.append(("yolox_custom", "FAIL", traceback.format_exc().strip().split("\n")[-1]))
        all_passed = False

    # 4. Validate doc generator can parse hubconf.py
    try:
        from tools.generate_hub_docs import _parse_hubconf_dependencies, _parse_hubconf_imports
        deps = _parse_hubconf_dependencies(os.path.join(_REPO_ROOT, "hubconf.py"))
        imports = _parse_hubconf_imports(os.path.join(_REPO_ROOT, "hubconf.py"))
        assert "torch" in deps, "Dependencies should include torch"
        assert len(imports) == 8, f"Expected 8 imports, got {len(imports)}"
        results.append(("generate_hub_docs parser", "PASS", f"deps={deps}, {len(imports)} imports"))
    except Exception:
        results.append(("generate_hub_docs parser", "FAIL", traceback.format_exc().strip().split("\n")[-1]))
        all_passed = False

    # Print results
    print()
    header = f"{'Entry Point':<30} {'Status':<8} {'Details'}"
    print(header)
    print("-" * len(header))
    for name, status, detail in results:
        marker = "✓" if status == "PASS" else "✗"
        print(f"  {marker} {name:<28} {status:<8} {detail}")
    print()

    total = len(results)
    passed = sum(1 for _, s, _ in results if s == "PASS")
    print(f"Results: {passed}/{total} passed")

    if all_passed:
        print("\n✓ All hub entry points validated successfully.")
        return 0
    else:
        print("\n✗ Some validations failed!")
        return 1


if __name__ == "__main__":
    sys.exit(main())
