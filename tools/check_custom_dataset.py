#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

"""
YOLOX Custom Dataset & Exp Validator
=====================================
A standalone diagnostic tool that verifies your custom Dataset and Exp
classes satisfy the interfaces required by YOLOX for training, evaluation,
and (optional) RAM/disk caching — *without* launching a full training run.

Usage
-----
    # Validate an Exp file (recommended — checks both Exp and Dataset):
    python tools/check_custom_dataset.py -f /path/to/your_exp.py

    # Validate a Dataset class directly (advanced):
    python tools/check_custom_dataset.py -f /path/to/your_dataset.py --mode dataset

    # Also exercise caching (creates a small RAM cache, then cleans up):
    python tools/check_custom_dataset.py -f /path/to/your_exp.py --test-cache

    # Limit the number of samples probed (default 5):
    python tools/check_custom_dataset.py -f /path/to/your_exp.py --num-samples 3

Exit codes:  0 = all checks passed,  1 = one or more checks failed.
"""

import argparse
import importlib.util
import inspect
import os
import sys
import traceback

import numpy as np

# ---------------------------------------------------------------------------
# Pretty helpers
# ---------------------------------------------------------------------------

_PASS = "\033[32m✓\033[0m"
_FAIL = "\033[31m✗\033[0m"
_WARN = "\033[33m!\033[0m"
_BOLD = "\033[1m"
_RESET = "\033[0m"

_results = {"pass": 0, "fail": 0, "warn": 0}


def _ok(msg):
    print(f"  {_PASS}  {msg}")
    _results["pass"] += 1


def _fail(msg, hint=""):
    print(f"  {_FAIL}  {msg}")
    if hint:
        for line in hint.strip().splitlines():
            print(f"       {line}")
    _results["fail"] += 1


def _warn(msg, hint=""):
    print(f"  {_WARN}  {msg}")
    if hint:
        for line in hint.strip().splitlines():
            print(f"       {line}")
    _results["warn"] += 1


def _section(title):
    print(f"\n{_BOLD}── {title} ──{_RESET}")


# ---------------------------------------------------------------------------
# Dynamic import helpers
# ---------------------------------------------------------------------------


def _ensure_repo_on_path():
    """Make sure the repo root (parent of tools/) is on sys.path."""
    here = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(here)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def _import_module_from_path(path):
    """Import an arbitrary .py file as a module."""
    _ensure_repo_on_path()
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        print(f"{_FAIL}  File not found: {path}")
        sys.exit(1)
    mod_name = os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    # Make sure the directory is on sys.path so relative imports inside work
    mod_dir = os.path.dirname(path)
    if mod_dir not in sys.path:
        sys.path.insert(0, mod_dir)
    try:
        spec.loader.exec_module(mod)
    except Exception:
        print(f"{_FAIL}  Failed to import {path}")
        traceback.print_exc()
        sys.exit(1)
    return mod


def _find_exp_class(mod):
    """Locate the Exp class inside an experiment module."""
    for name, obj in inspect.getmembers(mod, inspect.isclass):
        if name == "Exp":
            return obj
    return None


def _find_dataset_class(mod):
    """Locate the first Dataset subclass inside a module."""
    from yolox.data.datasets.datasets_wrapper import Dataset as YoloxDataset

    candidates = []
    for name, obj in inspect.getmembers(mod, inspect.isclass):
        if issubclass(obj, YoloxDataset) and obj is not YoloxDataset:
            candidates.append(obj)
    return candidates[0] if candidates else None


# ---------------------------------------------------------------------------
# Check functions — Dataset
# ---------------------------------------------------------------------------


def check_dataset_class(cls, num_samples, test_cache):
    """
    Validate a Dataset (or CacheDataset) subclass for training/eval readiness.
    """
    from yolox.data.datasets.datasets_wrapper import (
        CacheDataset,
        Dataset as YoloxDataset,
    )

    _section(f"Dataset class: {cls.__name__}")

    # ---- 1. Inheritance --------------------------------------------------
    if not issubclass(cls, YoloxDataset):
        _fail(
            f"{cls.__name__} does not inherit from yolox.data.Dataset",
            hint="Your class must do:\n"
            "  from yolox.data.datasets import Dataset  # or CacheDataset\n"
            "  class MyDataset(Dataset): ...",
        )
        return  # can't continue meaningfully
    _ok(f"inherits from yolox.data.Dataset")

    is_cache = issubclass(cls, CacheDataset)
    if is_cache:
        _ok(f"inherits from yolox.data.CacheDataset (caching supported)")

    # ---- 2. Instantiate (no-cache first) ---------------------------------
    _section("Instantiation (cache=False)")
    ds = None
    try:
        ds = _instantiate_dataset(cls, cache=False)
        _ok("constructed successfully with cache=False")
    except Exception as e:
        _fail(f"construction failed: {e}", hint=traceback.format_exc())
        return

    # ---- 3. __len__ ------------------------------------------------------
    _section("__len__")
    try:
        n = len(ds)
        if n <= 0:
            _fail(f"__len__ returned {n} (must be > 0)")
            return
        _ok(f"__len__() = {n}")
    except Exception as e:
        _fail(f"__len__() raised: {e}")
        return

    # ---- 4. input_dim property -------------------------------------------
    _section("input_dim property")
    try:
        dim = ds.input_dim
        if not (isinstance(dim, (tuple, list)) and len(dim) == 2):
            _fail(f"input_dim should be (h, w) tuple, got {type(dim).__name__}: {dim}")
        else:
            _ok(f"input_dim = {tuple(dim)}")
    except Exception as e:
        _fail(f"input_dim raised: {e}")

    # ---- 5. pull_item ----------------------------------------------------
    _section("pull_item(index)")
    has_pull_item = hasattr(ds, "pull_item") and callable(ds.pull_item)
    if not has_pull_item:
        _fail(
            "pull_item() not found",
            hint="Required by MosaicDetection.\n"
            "def pull_item(self, index):\n"
            "    # return (img, target, img_info, img_id)\n"
            "    img = self.read_img(index)  # or load_image(index)\n"
            "    target = self.load_anno(index)\n"
            "    return img, copy.deepcopy(target), (h, w), img_id",
        )
    else:
        indices = _sample_indices(n, num_samples)
        all_ok = True
        for idx in indices:
            try:
                result = ds.pull_item(idx)
                ok = _check_pull_item_result(result, idx)
                if not ok:
                    all_ok = False
            except Exception as e:
                _fail(f"pull_item({idx}) raised: {e}")
                all_ok = False
        if all_ok:
            _ok(f"pull_item() returned valid results for {len(indices)} sample(s)")

    # ---- 6. load_anno ----------------------------------------------------
    _section("load_anno(index)")
    has_load_anno = hasattr(ds, "load_anno") and callable(ds.load_anno)
    if not has_load_anno:
        _fail(
            "load_anno() not found",
            hint="Required by MosaicDetection.mixup().\n"
            "def load_anno(self, index):\n"
            "    # return np.ndarray of shape (num_objs, 5): [x1,y1,x2,y2,cls]",
        )
    else:
        indices = _sample_indices(n, num_samples)
        all_ok = True
        for idx in indices:
            try:
                anno = ds.load_anno(idx)
                ok = _check_anno(anno, idx)
                if not ok:
                    all_ok = False
            except Exception as e:
                _fail(f"load_anno({idx}) raised: {e}")
                all_ok = False
        if all_ok:
            _ok(f"load_anno() returned valid annotations for {len(indices)} sample(s)")

    # ---- 7. __getitem__ --------------------------------------------------
    _section("__getitem__(index)")
    indices = _sample_indices(n, num_samples)
    all_ok = True
    for idx in indices:
        try:
            result = ds[idx]
            ok = _check_getitem_result(result, idx)
            if not ok:
                all_ok = False
        except Exception as e:
            _fail(f"__getitem__({idx}) raised: {e}", hint=traceback.format_exc())
            all_ok = False
    if all_ok:
        _ok(f"__getitem__() returned valid results for {len(indices)} sample(s)")

    # ---- 8. mosaic_getitem decorator check -------------------------------
    _section("@Dataset.mosaic_getitem decorator")
    raw_getitem = type(ds).__getitem__
    # Unwrap if possible
    fn = raw_getitem
    while hasattr(fn, "__wrapped__"):
        fn = fn.__wrapped__
    if raw_getitem is fn:
        _warn(
            "__getitem__ may not be wrapped with @Dataset.mosaic_getitem",
            hint="This decorator is needed for YoloBatchSampler to\n"
            "toggle mosaic on/off.  Apply it like:\n"
            "  @Dataset.mosaic_getitem\n"
            "  def __getitem__(self, index): ...",
        )
    else:
        _ok("@Dataset.mosaic_getitem decorator detected")

    # ---- 9. enable_mosaic attribute --------------------------------------
    _section("enable_mosaic attribute")
    if hasattr(ds, "enable_mosaic"):
        _ok(f"enable_mosaic = {ds.enable_mosaic}")
    else:
        _fail(
            "enable_mosaic attribute missing",
            hint="Set in __init__: self.enable_mosaic = True\n"
            "(or inherit from Dataset which sets it automatically)",
        )

    # ---- 10. Cache test (optional) ---------------------------------------
    if test_cache:
        _check_cache(cls, ds, n, num_samples, is_cache)

    del ds


def _instantiate_dataset(cls, cache=False, cache_type="ram"):
    """
    Try to build the dataset with sensible defaults.  We inspect __init__
    signature and provide defaults for common parameter names.
    """
    sig = inspect.signature(cls.__init__)
    kwargs = {}
    defaults = {
        "data_dir": None,
        "json_file": None,
        "name": "train",
        "img_size": (416, 416),
        "input_dimension": (416, 416),
        "image_size": (416, 416),
        "preproc": None,
        "cache": cache,
        "cache_type": cache_type,
        "target_transform": None,
        "image_sets": [("2007", "trainval")],
        "dataset_name": "check",
    }
    for param_name, param in sig.parameters.items():
        if param_name == "self":
            continue
        if param_name in defaults:
            kwargs[param_name] = defaults[param_name]
        elif param.default is inspect.Parameter.empty:
            # Required param with no default — set to None and hope for the best
            kwargs[param_name] = None

    return cls(**kwargs)


def _sample_indices(n, num_samples):
    """Pick a few indices spread across the dataset."""
    num_samples = min(num_samples, n)
    if num_samples <= 0:
        return []
    step = max(n // num_samples, 1)
    return [i * step for i in range(num_samples)][:num_samples]


def _check_pull_item_result(result, idx):
    ok = True
    if not isinstance(result, (tuple, list)) or len(result) != 4:
        _fail(
            f"pull_item({idx}) must return (img, target, img_info, img_id), "
            f"got {type(result).__name__} of length {len(result) if hasattr(result, '__len__') else '?'}"
        )
        return False

    img, target, img_info, img_id = result

    # Image
    if not isinstance(img, np.ndarray):
        _fail(f"pull_item({idx}): img is {type(img).__name__}, expected np.ndarray")
        ok = False
    elif img.ndim not in (2, 3):
        _fail(f"pull_item({idx}): img.ndim = {img.ndim}, expected 2 or 3")
        ok = False
    elif img.ndim == 3 and img.shape[2] not in (1, 3, 4):
        _fail(f"pull_item({idx}): img channels = {img.shape[2]}, expected 1/3/4")
        ok = False

    # Target / labels
    if not isinstance(target, np.ndarray):
        _fail(f"pull_item({idx}): target is {type(target).__name__}, expected np.ndarray")
        ok = False
    elif target.ndim != 2 or target.shape[1] < 5:
        _fail(
            f"pull_item({idx}): target.shape = {target.shape}, expected (N, >=5) "
            "with columns [x1, y1, x2, y2, cls_id]"
        )
        ok = False

    # img_info
    if not isinstance(img_info, (tuple, list)) or len(img_info) < 2:
        _fail(f"pull_item({idx}): img_info should be (h, w) tuple, got {img_info}")
        ok = False

    return ok


def _check_anno(anno, idx):
    if not isinstance(anno, np.ndarray):
        _fail(f"load_anno({idx}): returned {type(anno).__name__}, expected np.ndarray")
        return False
    if anno.ndim == 2 and anno.shape[1] >= 5:
        return True
    if anno.ndim == 2 and anno.shape[0] == 0:
        return True  # empty annotation is valid
    _fail(
        f"load_anno({idx}): shape = {anno.shape}, expected (N, >=5) "
        "with columns [x1, y1, x2, y2, cls_id]"
    )
    return False


def _check_getitem_result(result, idx):
    if not isinstance(result, (tuple, list)) or len(result) != 4:
        _fail(
            f"__getitem__({idx}) must return (img, target, img_info, img_id), "
            f"got {type(result).__name__} of length {len(result) if hasattr(result, '__len__') else '?'}"
        )
        return False

    img, target, img_info, img_id = result

    ok = True
    # After preproc, img should be np.ndarray or torch.Tensor
    import torch

    if not isinstance(img, (np.ndarray, torch.Tensor)):
        _fail(f"__getitem__({idx}): img is {type(img).__name__}, expected ndarray or Tensor")
        ok = False

    if not isinstance(target, (np.ndarray, torch.Tensor)):
        _fail(f"__getitem__({idx}): target is {type(target).__name__}, expected ndarray or Tensor")
        ok = False
    elif isinstance(target, np.ndarray) and target.ndim == 2 and target.shape[1] < 5:
        _fail(f"__getitem__({idx}): target.shape = {target.shape}, last dim should be >= 5")
        ok = False

    return ok


# ---------------------------------------------------------------------------
# Check functions — Cache
# ---------------------------------------------------------------------------


def _check_cache(cls, ds_no_cache, n, num_samples, is_cache):
    from yolox.data.datasets.datasets_wrapper import CacheDataset

    _section("Cache test (cache=True, cache_type='ram')")

    if not is_cache:
        _warn(
            f"{cls.__name__} does not inherit CacheDataset — skipping cache test",
            hint="To enable caching, inherit from CacheDataset instead of Dataset.\n"
            "See yolox/data/datasets/coco.py for reference.",
        )
        return

    # Check read_img
    if not hasattr(ds_no_cache, "read_img"):
        _fail(
            "read_img() method not found",
            hint="CacheDataset requires read_img(self, index) decorated with\n"
            "@cache_read_img(use_cache=True).\n"
            "See yolox/data/datasets/datasets_wrapper.py.",
        )
        return

    # Check read_img can accept use_cache kwarg (added by @cache_read_img decorator).
    # inspect.signature follows @wraps to the original, so we probe by calling.
    try:
        ds_no_cache.read_img(0, use_cache=False)
        _ok("read_img() accepts use_cache keyword argument")
    except TypeError as e:
        if "use_cache" in str(e):
            _fail(
                "read_img() must accept a `use_cache` keyword argument",
                hint="Apply the decorator:\n"
                "  from yolox.data.datasets.datasets_wrapper import cache_read_img\n"
                "  @cache_read_img(use_cache=True)\n"
                "  def read_img(self, index): ...",
            )
            return
        else:
            _fail(f"read_img(0, use_cache=False) raised: {e}")
            return
    except Exception:
        pass  # Other errors (e.g., file not found) are fine; signature is OK

    # Actually instantiate with cache
    try:
        ds_cached = _instantiate_dataset(cls, cache=True, cache_type="ram")
        _ok("constructed successfully with cache=True, cache_type='ram'")
    except Exception as e:
        _fail(f"construction with cache=True failed: {e}", hint=traceback.format_exc())
        return

    # Verify imgs list populated
    if hasattr(ds_cached, "imgs") and ds_cached.imgs is not None:
        if len(ds_cached.imgs) == n:
            _ok(f"RAM cache populated: {n} images")
        else:
            _fail(f"RAM cache has {len(ds_cached.imgs)} entries, expected {n}")
    else:
        _fail("self.imgs is None after cache=True construction")

    # Try reading a cached image
    try:
        img = ds_cached.read_img(0)
        if isinstance(img, np.ndarray) and img.ndim in (2, 3):
            _ok(f"read_img(0) from cache: shape={img.shape}, dtype={img.dtype}")
        else:
            _fail(f"read_img(0) from cache returned unexpected result: {type(img)}")
    except Exception as e:
        _fail(f"read_img(0) from cache raised: {e}")

    del ds_cached


# ---------------------------------------------------------------------------
# Check functions — Exp
# ---------------------------------------------------------------------------


def check_exp_class(exp_cls, num_samples, test_cache):
    """Validate an Exp subclass for training/eval readiness."""
    from yolox.exp.base_exp import BaseExp

    _section(f"Exp class: {exp_cls.__name__}")

    # ---- 1. Inheritance --------------------------------------------------
    if not issubclass(exp_cls, BaseExp):
        _fail(
            f"{exp_cls.__name__} does not inherit from yolox.exp.BaseExp",
            hint="Your experiment must do:\n"
            "  from yolox.exp import Exp as MyExp  # or from yolox.exp.base_exp import BaseExp\n"
            "  class Exp(MyExp): ...",
        )
        return
    _ok(f"inherits from BaseExp")

    # ---- 2. Instantiate --------------------------------------------------
    try:
        exp = exp_cls()
        _ok("constructed successfully")
    except Exception as e:
        _fail(f"construction failed: {e}", hint=traceback.format_exc())
        return

    # ---- 3. Required attributes ------------------------------------------
    _section("Required attributes")
    required_attrs = {
        "num_classes": (int, "Number of object classes"),
        "input_size": (tuple, "(h, w) tuple, both multiples of 32"),
        "test_size": (tuple, "(h, w) tuple for evaluation"),
        "max_epoch": (int, "Total training epochs"),
        "warmup_epochs": (int, "Warmup epochs"),
        "data_num_workers": (int, "DataLoader workers"),
    }
    for attr, (expected_type, desc) in required_attrs.items():
        val = getattr(exp, attr, "__MISSING__")
        if val == "__MISSING__":
            _fail(f"exp.{attr} is missing — {desc}")
        elif not isinstance(val, expected_type):
            _fail(f"exp.{attr} = {val!r}, expected {expected_type.__name__}")
        else:
            _ok(f"exp.{attr} = {val}")

    # input_size must be multiples of 32
    input_size = getattr(exp, "input_size", None)
    if isinstance(input_size, tuple) and len(input_size) == 2:
        h, w = input_size
        if h % 32 != 0 or w % 32 != 0:
            _fail(f"input_size {input_size} is not a multiple of 32")
        else:
            _ok(f"input_size is a multiple of 32")

    # ---- 4. Required methods ---------------------------------------------
    _section("Required methods")
    required_methods = [
        ("get_model", "build the model"),
        ("get_dataset", "create training dataset"),
        ("get_data_loader", "create training DataLoader"),
        ("get_optimizer", "create optimizer"),
        ("get_lr_scheduler", "create LR scheduler"),
        ("get_evaluator", "create evaluator for validation"),
        ("eval", "run evaluation"),
    ]
    for method_name, desc in required_methods:
        fn = getattr(exp, method_name, None)
        if fn is None or not callable(fn):
            _fail(f"exp.{method_name}() is missing — needed to {desc}")
        else:
            _ok(f"exp.{method_name}() exists")

    # ---- 5. get_dataset() ------------------------------------------------
    _section("exp.get_dataset(cache=False)")
    ds = None
    try:
        ds = exp.get_dataset(cache=False, cache_type="ram")
        _ok("get_dataset() returned successfully")
    except TypeError:
        # Try without cache_type
        try:
            ds = exp.get_dataset(cache=False)
            _ok("get_dataset(cache=False) returned successfully")
        except Exception as e:
            _fail(f"get_dataset() raised: {e}", hint=traceback.format_exc())
            return
    except Exception as e:
        _fail(f"get_dataset() raised: {e}", hint=traceback.format_exc())
        return

    # ---- 6. Validate the returned dataset --------------------------------
    from yolox.data.datasets.datasets_wrapper import Dataset as YoloxDataset

    if not isinstance(ds, YoloxDataset):
        _fail(
            f"get_dataset() returned {type(ds).__name__}, expected a yolox Dataset subclass",
        )
        return
    _ok(f"returned {type(ds).__name__} (a valid yolox Dataset)")

    # Now run all dataset checks on the returned object
    _run_dataset_checks(ds, num_samples, test_cache)

    # ---- 7. get_eval_dataset() (optional but recommended) ----------------
    _section("exp.get_eval_dataset() [optional but recommended]")
    if hasattr(exp, "get_eval_dataset"):
        try:
            eval_ds = exp.get_eval_dataset()
            if isinstance(eval_ds, YoloxDataset):
                _ok(f"get_eval_dataset() returned {type(eval_ds).__name__}")
                # Quick sanity: len and __getitem__
                try:
                    n = len(eval_ds)
                    _ok(f"eval dataset __len__() = {n}")
                    if n > 0:
                        result = eval_ds[0]
                        if isinstance(result, (tuple, list)) and len(result) == 4:
                            _ok("eval dataset __getitem__(0) returns 4-tuple")
                        else:
                            _fail("eval dataset __getitem__(0) did not return a 4-tuple")
                except Exception as e:
                    _fail(f"eval dataset sanity check failed: {e}")
            else:
                _fail(f"get_eval_dataset() returned {type(eval_ds).__name__}, not a yolox Dataset")
            del eval_ds
        except Exception as e:
            _fail(f"get_eval_dataset() raised: {e}", hint=traceback.format_exc())
    else:
        _warn(
            "get_eval_dataset() not defined — evaluation won't work unless you override get_evaluator()",
        )

    # ---- 8. MosaicDetection wrapping compatibility -----------------------
    _section("MosaicDetection wrapping compatibility")
    _check_mosaic_compat(ds)

    del ds


def _run_dataset_checks(ds, num_samples, test_cache):
    """Run the same checks we'd run in dataset-only mode, but on an existing instance."""
    from yolox.data.datasets.datasets_wrapper import CacheDataset

    n = len(ds)
    if n <= 0:
        _fail(f"Dataset __len__() = {n}, cannot continue")
        return
    _ok(f"__len__() = {n}")

    # input_dim
    try:
        dim = ds.input_dim
        _ok(f"input_dim = {tuple(dim)}")
    except Exception as e:
        _fail(f"input_dim raised: {e}")

    # pull_item
    if hasattr(ds, "pull_item") and callable(ds.pull_item):
        indices = _sample_indices(n, num_samples)
        ok = True
        for idx in indices:
            try:
                result = ds.pull_item(idx)
                if not _check_pull_item_result(result, idx):
                    ok = False
            except Exception as e:
                _fail(f"pull_item({idx}) raised: {e}")
                ok = False
        if ok:
            _ok(f"pull_item() OK for {len(indices)} sample(s)")
    else:
        _fail("pull_item() not found on dataset")

    # load_anno
    if hasattr(ds, "load_anno") and callable(ds.load_anno):
        indices = _sample_indices(n, min(num_samples, n))
        ok = True
        for idx in indices:
            try:
                anno = ds.load_anno(idx)
                if not _check_anno(anno, idx):
                    ok = False
            except Exception as e:
                _fail(f"load_anno({idx}) raised: {e}")
                ok = False
        if ok:
            _ok(f"load_anno() OK for {len(indices)} sample(s)")
    else:
        _fail("load_anno() not found on dataset")

    # __getitem__
    indices = _sample_indices(n, num_samples)
    ok = True
    for idx in indices:
        try:
            result = ds[idx]
            if not _check_getitem_result(result, idx):
                ok = False
        except Exception as e:
            _fail(f"__getitem__({idx}) raised: {e}")
            ok = False
    if ok:
        _ok(f"__getitem__() OK for {len(indices)} sample(s)")

    # Cache test
    if test_cache:
        _check_cache(type(ds), ds, n, num_samples, issubclass(type(ds), CacheDataset))


def _check_mosaic_compat(ds):
    """Verify that the dataset can be wrapped by MosaicDetection."""
    from yolox.data.datasets.mosaicdetection import MosaicDetection
    from yolox.data import TrainTransform

    # MosaicDetection needs: pull_item, load_anno, input_dim, __len__
    missing = []
    if not (hasattr(ds, "pull_item") and callable(ds.pull_item)):
        missing.append("pull_item")
    if not (hasattr(ds, "load_anno") and callable(ds.load_anno)):
        missing.append("load_anno")
    if not hasattr(ds, "input_dim"):
        missing.append("input_dim")
    if missing:
        _fail(f"MosaicDetection requires these on the inner dataset: {', '.join(missing)}")
        return

    # Try actually wrapping it
    try:
        preproc = TrainTransform(max_labels=50, flip_prob=0.5, hsv_prob=1.0)
        mosaic_ds = MosaicDetection(
            dataset=ds,
            mosaic=True,
            img_size=ds.input_dim,
            preproc=preproc,
            degrees=10.0,
            translate=0.1,
            mosaic_scale=(0.5, 1.5),
            mixup_scale=(0.5, 1.5),
            shear=2.0,
            enable_mixup=True,
            mosaic_prob=1.0,
            mixup_prob=1.0,
        )
        _ok("MosaicDetection wrapping succeeded")

        # Try __getitem__ through the wrapper
        result = mosaic_ds[0]
        if isinstance(result, (tuple, list)) and len(result) == 4:
            img, target, img_info, img_id = result
            if isinstance(img, np.ndarray) and img.ndim == 3:
                _ok(f"MosaicDetection[0] → img shape {img.shape}, target shape {target.shape}")
            else:
                _fail(f"MosaicDetection[0]: img type = {type(img).__name__}")
        else:
            _fail(f"MosaicDetection[0] did not return a 4-tuple")

        del mosaic_ds
    except Exception as e:
        _fail(f"MosaicDetection wrapping failed: {e}", hint=traceback.format_exc())


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(
        description="YOLOX Custom Dataset & Exp Validator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "-f", "--file", required=True,
        help="Path to your custom exp.py or dataset.py file",
    )
    parser.add_argument(
        "--mode", choices=["exp", "dataset", "auto"], default="auto",
        help="'exp' checks Exp class, 'dataset' checks Dataset class, "
             "'auto' detects which is present (default: auto)",
    )
    parser.add_argument(
        "--num-samples", type=int, default=5,
        help="Number of random samples to probe (default: 5)",
    )
    parser.add_argument(
        "--test-cache", action="store_true",
        help="Also test RAM caching (instantiates dataset with cache=True)",
    )
    args = parser.parse_args()

    print(f"\n{_BOLD}╔══════════════════════════════════════════╗{_RESET}")
    print(f"{_BOLD}║  YOLOX Custom Dataset & Exp Validator   ║{_RESET}")
    print(f"{_BOLD}╚══════════════════════════════════════════╝{_RESET}")
    print(f"  File: {args.file}")
    print(f"  Mode: {args.mode}")
    print(f"  Samples: {args.num_samples}")
    print(f"  Cache test: {'yes' if args.test_cache else 'no'}")

    mod = _import_module_from_path(args.file)

    if args.mode == "auto":
        exp_cls = _find_exp_class(mod)
        ds_cls = _find_dataset_class(mod)
        if exp_cls is not None:
            args.mode = "exp"
        elif ds_cls is not None:
            args.mode = "dataset"
        else:
            print(f"\n{_FAIL}  Could not find an Exp or Dataset subclass in {args.file}")
            print("  Make sure your file defines a class named 'Exp' or a subclass of yolox.data.Dataset")
            sys.exit(1)

    if args.mode == "exp":
        exp_cls = _find_exp_class(mod)
        if exp_cls is None:
            print(f"\n{_FAIL}  No class named 'Exp' found in {args.file}")
            sys.exit(1)
        check_exp_class(exp_cls, args.num_samples, args.test_cache)
    elif args.mode == "dataset":
        ds_cls = _find_dataset_class(mod)
        if ds_cls is None:
            print(f"\n{_FAIL}  No Dataset subclass found in {args.file}")
            sys.exit(1)
        check_dataset_class(ds_cls, args.num_samples, args.test_cache)

    # Summary
    _section("Summary")
    total = _results["pass"] + _results["fail"] + _results["warn"]
    print(f"  Passed: {_results['pass']}/{total}")
    print(f"  Failed: {_results['fail']}/{total}")
    print(f"  Warnings: {_results['warn']}/{total}")

    if _results["fail"] > 0:
        print(f"\n  {_FAIL}  {_BOLD}Validation FAILED{_RESET} — fix the issues above before training.")
        sys.exit(1)
    elif _results["warn"] > 0:
        print(f"\n  {_WARN}  {_BOLD}Validation passed with warnings{_RESET} — review warnings above.")
        sys.exit(0)
    else:
        print(f"\n  {_PASS}  {_BOLD}All checks passed!{_RESET} Your dataset/exp is ready for training.")
        sys.exit(0)


if __name__ == "__main__":
    main()
